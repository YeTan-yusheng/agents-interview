import json
import logging
import time
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload
from langchain_core.messages import HumanMessage, SystemMessage
from collections.abc import AsyncIterator

from fastapi import HTTPException

from app.agents.interview_graph import build_interviewer_system_prompt, delete_thread_checkpoints, get_turn_graph
from app.core.progress import STAGE_PREFIX, stage_label
from app.core.prompt_guard import clip
from app.core.scenes import session_rounds
from app.exceptions import InterviewNotFoundError, InterviewCloseError, InterviewBusyError, QuotaExceededError
from app.models.interview import Interview, Message, QuestionScore, STATUS_COMPLETED, STATUS_ONGOING
from app.core.llm import get_model
from app.core.config import settings
from app.exceptions import llmError
from app.schemas.interview import InterviewCreate, InterviewOut, ReviewReportOut

logger = logging.getLogger(__name__)

ROLE_INTERVIEWER = "interviewer"
ROLE_CANDIDATE = "candidate"

MAX_HISTORY = 20

_ROLE_BY_HISTORY = {"assistant": ROLE_INTERVIEWER, "user": ROLE_CANDIDATE}

# 进程内会话流互斥：同一场面试同时只允许一条图执行流（回答或结束），避免并发写坏 checkpoint
_STREAM_STALE_SEC = 1800.0
_claimed_interviews: dict[int, float] = {}


def claim_interview_stream(interview_id: int) -> bool:
    now = time.monotonic()
    for iid in [k for k, t in _claimed_interviews.items() if now - t > _STREAM_STALE_SEC]:
        _claimed_interviews.pop(iid, None)
    if interview_id in _claimed_interviews:
        return False
    _claimed_interviews[interview_id] = now
    return True


def release_interview_stream(interview_id: int) -> None:
    _claimed_interviews.pop(interview_id, None)


def reset_stream_claims() -> None:
    """测试清理用：清空所有进程内流占用标记。"""
    _claimed_interviews.clear()


def active_interview_stream_ids() -> set[str]:
    """返回当前活跃中的会话 thread_id 集合（同时清理超时残留）。"""
    now = time.monotonic()
    for iid in [k for k, t in _claimed_interviews.items() if now - t > _STREAM_STALE_SEC]:
        _claimed_interviews.pop(iid, None)
    return {str(k) for k in _claimed_interviews}


def serialize_interview(interview: Interview) -> InterviewOut:
    """序列化面试详情；进行中的会话不泄露逐题评分明细与复盘报告，完赛后统一返回。"""
    out = InterviewOut.model_validate(interview)
    if interview.status != STATUS_COMPLETED:
        out.question_scores = []
        out.report = None
        return out
    if interview.report_json:
        try:
            raw = json.loads(interview.report_json)
            if isinstance(raw, dict):
                raw["question_scores"] = [q.model_dump() for q in out.question_scores]
                out.report = ReviewReportOut.model_validate(raw)
        except Exception:
            out.report = None
    return out


def sync_projection(
    db: AsyncSession,
    interview: Interview,
    history: list[dict],
    scores: list[dict] | None = None,
    current_round: str | None = None,
) -> None:
    """投影对账：以 checkpoint 为准，DB 缺几行补几行（幂等）"""
    for i in range(len(interview.messages), len(history)):
        m = history[i]
        db.add(
            Message(
                interview_id=interview.id,
                role=_ROLE_BY_HISTORY[m["role"]],
                content=m["content"],
                round=str(m.get("round") or ""),
                is_followup=bool(m.get("is_followup")),
                probe_focus=str(m.get("probe_focus") or ""),
            )
        )
    if scores:
        existing_scores = len(getattr(interview, "question_scores", []) or [])
        for idx in range(existing_scores, len(scores)):
            s = scores[idx]
            db.add(
                QuestionScore(
                    interview_id=interview.id,
                    question_index=idx + 1,
                    round=str(s.get("round") or ""),
                    question=str(s.get("question") or ""),
                    answer=str(s.get("answer") or ""),
                    summary=str(s.get("summary") or "")[:255],
                    dimensions_json=json.dumps(s.get("dimensions") or [], ensure_ascii=False),
                )
            )
    if current_round:
        interview.current_round = current_round


async def assert_interview_quota(db: AsyncSession, user_id: int) -> None:
    limit = settings.max_interviews_per_user
    if limit <= 0:
        return
    total = await db.scalar(
        select(func.count()).select_from(Interview).where(Interview.user_id == user_id)
    )
    if (total or 0) >= limit:
        raise QuotaExceededError(f"每个账号最多创建 {limit} 场面试，请先清理历史记录")


async def start_interview(db: AsyncSession, user_id: int, payload: InterviewCreate) -> Interview:
    await assert_interview_quota(db, user_id)
    picked_rounds = session_rounds(payload.scene, payload.rounds)
    first_round = picked_rounds[0]
    interview = Interview(
        user_id=user_id,
        topic=payload.topic,
        scene=payload.scene,
        company=payload.company,
        position=payload.position,
        difficulty=payload.difficulty,
        selected_rounds=",".join(picked_rounds) if payload.rounds else "",
        current_round=first_round,
    )
    db.add(interview)
    await db.flush()

    claim_interview_stream(interview.id)
    try:
        question = await generate_question(
            topic=payload.topic,
            scene_key=payload.scene,
            round_key=first_round,
            target=payload.company,
            position=payload.position,
            difficulty=payload.difficulty,
        )

        graph = get_turn_graph()
        await graph.ainvoke({
            "history": [{"role": "assistant", "content": question, "round": first_round, "is_followup": False, "probe_focus": ""}],
            "answer": "",
            "mode": "",
            "scene": payload.scene,
            "company": payload.company,
            "position": payload.position,
            "topic": payload.topic,
            "difficulty": payload.difficulty,
            "rounds": picked_rounds,
            "current_round": first_round,
            "round_no": 0,
            "max_rounds": settings.max_rounds,
            "asked_in_round": 1,
            "followup_count": 0,
            "ask_mode": "new",
            "probe": None,
            "next_action": "ask_llm",
            "scores": [],
            "follow_up": "",
            "finished": False,
            "evaluation": "",
        }, config={"configurable": {"thread_id": str(interview.id)}})

        message = Message(
            interview_id=interview.id,
            role=ROLE_INTERVIEWER,
            content=question,
            round=first_round,
            is_followup=False,
            probe_focus="",
        )
        db.add(message)

        await db.commit()
        await db.refresh(interview, attribute_names=["messages", "question_scores", "created_at"])
    finally:
        release_interview_stream(interview.id)

    logger.info(
        "面试开始 id=%s user_id=%s scene=%s round=%s topic=%s",
        interview.id, user_id, payload.scene, first_round, payload.topic,
    )
    return interview


async def create_interview_shell(db: AsyncSession, user_id: int, payload: InterviewCreate) -> Interview:
    """流式开场前先创建持久化会话外壳，拿到 interview_id 后立刻返回 SSE 首帧。"""
    await assert_interview_quota(db, user_id)
    picked_rounds = session_rounds(payload.scene, payload.rounds)
    first_round = picked_rounds[0]
    interview = Interview(
        user_id=user_id,
        topic=payload.topic,
        scene=payload.scene,
        company=payload.company,
        position=payload.position,
        difficulty=payload.difficulty,
        selected_rounds=",".join(picked_rounds) if payload.rounds else "",
        current_round=first_round,
    )
    db.add(interview)
    await db.commit()
    await db.refresh(interview, attribute_names=["messages", "question_scores", "created_at"])
    return interview


async def stream_start_interview(
    db: AsyncSession, interview: Interview, payload: InterviewCreate
) -> AsyncIterator[dict]:
    """流式会前准备 + 提问首题：产出 session / progress / token / end 事件。"""
    yield {"type": "session", "interview_id": interview.id}

    graph = get_turn_graph()
    cfg = {"configurable": {"thread_id": str(interview.id)}}
    picked_rounds = session_rounds(payload.scene, payload.rounds)
    init_state = {
        "history": [],
        "answer": "",
        "mode": "start",
        "scene": payload.scene,
        "company": payload.company,
        "position": payload.position,
        "topic": payload.topic,
        "jd_text": payload.jd_text,
        "resume_text": payload.resume_text,
        "difficulty": payload.difficulty,
        "rounds": picked_rounds,
        "current_round": picked_rounds[0],
        "round_no": 0,
        "max_rounds": settings.max_rounds,
        "asked_in_round": 0,
        "followup_count": 0,
        "ask_mode": "new",
        "probe": None,
        "next_action": "ask_llm",
        "scores": [],
        "follow_up": "",
        "finished": False,
        "evaluation": "",
    }

    try:
        async for event in graph.astream_events(init_state, config=cfg, version="v2"):
            kind = event["event"]
            name = event.get("name") or ""
            if kind in ("on_chain_start", "on_chain_end") and name.startswith(STAGE_PREFIX):
                label = stage_label(name, payload.scene)
                if label:
                    yield {
                        "type": "progress",
                        "stage": name,
                        "label": label,
                        "state": "start" if kind == "on_chain_start" else "done",
                    }
            elif kind == "on_chat_model_stream" and (event.get("metadata") or {}).get("langgraph_node") == "ask_llm":
                delta = getattr(event["data"].get("chunk"), "content", "")
                if isinstance(delta, str) and delta:
                    yield {"type": "token", "content": delta}
    except Exception as exc:
        logger.exception("会前准备流式执行失败 id=%s", interview.id)
        if not interview.messages:
            try:
                await db.delete(interview)
                await db.commit()
            except Exception:
                await db.rollback()
        if isinstance(exc, llmError):
            yield {"type": "error", "message": str(exc)}
        else:
            yield {"type": "error", "message": f"会前准备失败（{type(exc).__name__}），请稍后重试"}
        return

    state = (await graph.aget_state(cfg)).values
    sync_projection(
        db,
        interview,
        state.get("history") or [],
        scores=state.get("scores"),
        current_round=state.get("current_round"),
    )
    await db.commit()
    await db.refresh(interview, attribute_names=["messages", "question_scores"])
    yield {"type": "end", "interview": serialize_interview(interview).model_dump(mode="json")}


async def get_interview(db: AsyncSession, interview_id: int, user_id: int) -> Interview:
    interview = await db.scalar(
        select(Interview)
        .options(selectinload(Interview.messages), selectinload(Interview.question_scores))
        .where(
            Interview.id == interview_id,
            Interview.user_id == user_id,
        )
    )
    if not interview:
        raise InterviewNotFoundError()
    return interview


async def list_interviews(
    db: AsyncSession, user_id: int, limit: int = 20, offset: int = 0
) -> list[Interview]:
    interviews = await db.execute(
        select(Interview)
        .where(Interview.user_id == user_id)
        .order_by(Interview.id.desc())
        .offset(offset)
        .limit(limit)
    )

    return list(interviews.scalars().all())


async def generate_question(
    topic: str,
    scene_key: str = "job",
    round_key: str = "hr",
    target: str = "",
    position: str = "",
    difficulty: str = "standard",
) -> str:
    start = time.perf_counter()
    sys_prompt = build_interviewer_system_prompt(
        scene_key=scene_key,
        round_key=round_key,
        target=target,
        position=position,
        topic=topic,
        difficulty=difficulty,
    )

    try:
        resp = await get_model().ainvoke([
            SystemMessage(content=sys_prompt),
            HumanMessage(content=f"请提出开场第一个问题。目标与方向：{clip(topic, 200)}"),
        ])
    except Exception as exc:
        logger.error("LLM 调用失败 topic=%s error=%s", topic, exc)
        raise llmError() from exc

    duration_ms = (time.perf_counter() - start) * 1000
    question = (resp.content or "").strip()
    logger.info("生成首题完成 topic=%s duration=%.0fms", topic, duration_ms)

    return question


async def _ensure_seeded(graph, cfg: dict, interview: Interview) -> None:
    """老对话/缺失 checkpoint 时从 DB 补种初始状态。"""
    snap = await graph.aget_state(cfg)
    if snap.values:
        return
    history = [
        {
            "role": "assistant" if m.role == ROLE_INTERVIEWER else "user",
            "content": m.content,
            "round": m.round or interview.current_round,
            "is_followup": bool(m.is_followup),
            "probe_focus": m.probe_focus or "",
        }
        for m in interview.messages[-MAX_HISTORY:]
    ]
    round_no = sum(1 for m in interview.messages if m.role == ROLE_CANDIDATE)
    await graph.ainvoke({
        "history": history,
        "answer": "",
        "mode": "",
        "scene": interview.scene,
        "company": interview.company,
        "position": interview.position,
        "topic": interview.topic,
        "difficulty": interview.difficulty,
        "rounds": interview.rounds,
        "current_round": interview.current_round,
        "round_no": round_no,
        "max_rounds": settings.max_rounds,
        "asked_in_round": 1,
        "followup_count": 0,
        "ask_mode": "new",
        "probe": None,
        "next_action": "ask_llm",
        "scores": [],
        "follow_up": "",
        "finished": False,
        "evaluation": "",
    }, config=cfg)


async def stream_answer(db: AsyncSession, interview: Interview, content: str) -> AsyncIterator[dict]:
    """流式回答面试"""
    graph = get_turn_graph()
    cfg = {"configurable": {"thread_id": str(interview.id)}}

    await _ensure_seeded(graph, cfg, interview)

    try:
        async for event in graph.astream_events({"answer": content, "mode": ""}, config=cfg, version="v2"):
            if event["event"] != "on_chat_model_stream":
                continue
            if event.get("metadata", {}).get("langgraph_node") != "ask_llm":
                continue

            delta = getattr(event["data"].get("chunk"), "content", "")
            if isinstance(delta, str) and delta:
                yield {"type": "token", "content": delta}

    except Exception as exc:
        logger.exception("回答流式执行失败 id=%s", interview.id)
        if isinstance(exc, llmError):
            yield {"type": "error", "message": str(exc)}
        else:
            yield {"type": "error", "message": f"面试服务内部错误（{type(exc).__name__}），请稍后重试"}
        return

    # 终态从事实源读
    state = (await graph.aget_state(cfg)).values

    sync_projection(
        db,
        interview,
        state["history"],
        scores=state.get("scores"),
        current_round=state.get("current_round"),
    )

    if state.get("finished"):
        interview.status = STATUS_COMPLETED
        interview.evaluation = state.get("evaluation")
        if state.get("report"):
            interview.report_json = json.dumps(state["report"], ensure_ascii=False)

    await db.commit()
    await db.refresh(interview, attribute_names=["messages", "question_scores"])
    yield {"type": "end", "interview": serialize_interview(interview).model_dump(mode="json")}


async def finish_interview(db: AsyncSession, interview_id: int, user_id: int) -> Interview:
    interview = await get_interview(db, interview_id, user_id)
    assert_ongoing(interview)

    if not claim_interview_stream(interview.id):
        raise InterviewBusyError("上一条回答还在处理中，请稍候再结束")

    try:
        graph = get_turn_graph()
        cfg = {"configurable": {"thread_id": str(interview.id)}}
        await _ensure_seeded(graph, cfg, interview)

        state = await graph.ainvoke({"answer": "", "mode": "finish", "early_exit": True}, config=cfg)

        sync_projection(
            db,
            interview,
            state["history"],
            scores=state.get("scores"),
            current_round=state.get("current_round"),
        )
        interview.status = STATUS_COMPLETED
        interview.evaluation = state.get("evaluation")
        if state.get("report"):
            interview.report_json = json.dumps(state["report"], ensure_ascii=False)

        await db.commit()
        await db.refresh(interview, attribute_names=["messages", "question_scores"])
        logger.info("面试完成 id=%s user_id=%s", interview_id, user_id)
        return interview
    finally:
        release_interview_stream(interview.id)


async def get_interview_report(db: AsyncSession, interview_id: int, user_id: int) -> ReviewReportOut:
    interview = await get_interview(db, interview_id, user_id)
    out = serialize_interview(interview)
    if interview.status != STATUS_COMPLETED or out.report is None:
        raise HTTPException(status_code=404, detail="复盘报告尚未生成")
    return out.report


async def delete_interview(db: AsyncSession, interview_id: int, user_id: int) -> int:
    interview = await get_interview(db, interview_id, user_id)
    if not claim_interview_stream(interview.id):
        raise InterviewBusyError("该面试正在处理中，请稍后再删除")
    try:
        await delete_thread_checkpoints(str(interview.id))
        await db.delete(interview)
        await db.commit()
        logger.info("面试已删除 id=%s user_id=%s", interview_id, user_id)
        return interview_id
    finally:
        release_interview_stream(interview.id)


def assert_ongoing(interview: Interview) -> None:
    if interview.status != STATUS_ONGOING:
        logger.warning("面试已经结束 id=%s", interview.id)
        raise InterviewCloseError()
