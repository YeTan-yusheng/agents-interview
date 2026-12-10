import json
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage

from app.agents import interview_graph
from app.agents.review_coach import ReviewCoachAgent
from app.core import llm as llm_mod
from app.core.config import settings
from app.services import interview_service


async def _auth_headers(client, username: str) -> dict[str, str]:
    await client.post("/api/users", json={"username": username, "password": "password123"})
    login = await client.post("/api/users/login", json={"username": username, "password": "password123"})
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


async def test_review_coach_empty_scores_and_json_fallback(monkeypatch):
    coach = ReviewCoachAgent()

    # 1. 无评分提前结束：不调 LLM，给出默认引导建议
    empty_report = await coach.generate(
        scene_key="job",
        company="字节跳动",
        position="后端开发",
        topic="字节跳动 · 后端开发",
        difficulty="standard",
        history=[],
        scores=[],
        is_early_exit=True,
    )
    assert empty_report["total_score"] == 0.0
    assert empty_report["is_early_exit"] is True
    assert len(empty_report["improvement_plan"]) == 5
    assert "提前结束" in empty_report["markdown"]

    # 2. 有评分但 LLM 计划解析失败：按考研场景给出兜底计划，并正确汇总雷达与优短板
    bad_model = GenericFakeChatModel(messages=iter([AIMessage(content="not json plan")]))
    monkeypatch.setattr(llm_mod, "get_model", lambda: bad_model)

    kaoyan_report = await coach.generate(
        scene_key="kaoyan",
        company="浙江大学",
        position="计算机科学与技术",
        topic="浙江大学 · 计算机科学与技术",
        difficulty="intense",
        history=[{"role": "user", "content": "我的毕设做了分布式缓存"}],
        scores=[
            {
                "round": "english",
                "dimensions": [
                    {"dimension": "英语表达", "score": 88.0, "comment": "流利"},
                    {"dimension": "听力理解", "score": 72.0, "comment": "基本听懂"},
                ],
            },
            {
                "round": "major",
                "dimensions": [
                    {"dimension": "专业基础", "score": 80.0, "comment": "扎实"},
                    {"dimension": "学术思维", "score": 65.0, "comment": "需加强"},
                ],
            },
        ],
        is_early_exit=False,
    )
    assert kaoyan_report["scene"] == "kaoyan"
    assert kaoyan_report["total_score"] == 76.25
    assert kaoyan_report["rounds_done"] == ["english", "major"]
    assert "英语表达" in kaoyan_report["highlights"][0]
    assert "学术思维" in kaoyan_report["weaknesses"][-1]
    assert any("复试" in p for p in kaoyan_report["improvement_plan"])


async def test_report_endpoint_and_delete_cascade_and_isolation(client, monkeypatch):
    monkeypatch.setattr(settings, "max_rounds", 3)
    main_model = GenericFakeChatModel(
        messages=iter(
            [
                AIMessage(content="第一题：讲讲索引"),
                AIMessage(content="第二题：讲讲事务隔离级别"),
                AIMessage(content=json.dumps(["第1周：补齐锁机制", "第1周：练习表达", "第2周：刷真题", "第3周：模拟面试", "第4周：复盘验收"], ensure_ascii=False)),
            ]
        )
    )
    fast_model = GenericFakeChatModel(
        messages=iter(
            [
                AIMessage(content='{"summary": "较好", "dimensions": [{"dimension": "技术深度", "score": 82, "comment": "ok"}, {"dimension": "沟通表达", "score": 78, "comment": "ok"}]}'),
                AIMessage(content='{"has_practice": true, "has_data": false, "has_tradeoff": false, "action": "next_question", "reason": "换题", "focus": "无", "angle": ""}'),
            ]
        )
    )
    monkeypatch.setattr(interview_service, "get_model", lambda: main_model)
    monkeypatch.setattr(interview_graph, "get_model", lambda: main_model)
    monkeypatch.setattr(llm_mod, "get_model", lambda: main_model)
    monkeypatch.setattr(llm_mod, "get_fast_model", lambda: fast_model)

    alice = await _auth_headers(client, "alice")
    bob = await _auth_headers(client, "bob")

    created = await client.post(
        "/api/interview",
        json={"scene": "job", "company": "字节跳动", "position": "后端", "rounds": ["hr", "tech"]},
        headers=alice,
    )
    assert created.status_code == 201
    iid = created.json()["id"]

    # 进行中调用 /report 返回 404
    assert (await client.get(f"/api/interview/{iid}/report", headers=alice)).status_code == 404

    # 回答一题后手动提前结束
    ans = await client.post(f"/api/interview/{iid}/answer", json={"content": "B+树适合范围查询"}, headers=alice)
    assert ans.status_code == 200

    fin = await client.post(f"/api/interview/{iid}/finish", headers=alice)
    assert fin.status_code == 200
    assert fin.json()["has_report"] is True
    assert fin.json()["report"]["is_early_exit"] is True

    rep = await client.get(f"/api/interview/{iid}/report", headers=alice)
    assert rep.status_code == 200
    rep_body = rep.json()
    assert rep_body["company"] == "字节跳动"
    assert len(rep_body["question_scores"]) == 1
    assert "第1周：补齐锁机制" in rep_body["improvement_plan"]

    # 跨用户删除返回 404
    assert (await client.delete(f"/api/interview/{iid}", headers=bob)).status_code == 404

    # 流占用期间删除返回 429
    assert interview_service.claim_interview_stream(iid) is True
    try:
        assert (await client.delete(f"/api/interview/{iid}", headers=alice)).status_code == 429
    finally:
        interview_service.release_interview_stream(iid)

    # 正常删除：DB 与 checkpointer 均清理干净
    deleted = await client.delete(f"/api/interview/{iid}", headers=alice)
    assert deleted.status_code == 200
    assert deleted.json()["deleted"] == iid
    assert (await client.get(f"/api/interview/{iid}", headers=alice)).status_code == 404
    snap = await interview_graph.get_turn_graph().aget_state({"configurable": {"thread_id": str(iid)}})
    assert not snap.values


async def test_stream_start_failure_cleans_up_empty_shell(client, monkeypatch):
    class BoomModel(GenericFakeChatModel):
        def _generate(self, messages, stop=None, run_manager=None, **kwargs):
            raise RuntimeError("upstream down")

    boom = BoomModel(messages=iter([AIMessage(content="never")]))
    monkeypatch.setattr(interview_service, "get_model", lambda: boom)
    monkeypatch.setattr(interview_graph, "get_model", lambda: boom)
    monkeypatch.setattr(llm_mod, "get_model", lambda: boom)

    alice = await _auth_headers(client, "alice")
    resp = await client.post(
        "/api/interview/start",
        json={"scene": "job", "company": "字节跳动", "rounds": ["hr"]},
        headers=alice,
    )
    assert resp.status_code == 200
    assert "error" in resp.text

    # 空壳记录已被自动清理，不留 0 消息僵尸场次
    items = (await client.get("/api/interview", headers=alice)).json()
    assert items == []
