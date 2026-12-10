import json
from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession
from fastapi.responses import StreamingResponse

from app.api.deps import get_current_user, get_db
from app.core import throttle
from app.exceptions import InterviewBusyError
from app.models.user import User
from app.services import interview_service
from app.schemas.interview import (
    InterviewOut,
    InterviewSummaryOut,
    InterviewCreate,
    AnswerCreate,
    ReviewReportOut,
)

router = APIRouter(prefix="/interview", tags=["面试"])


@router.post("", response_model=InterviewOut, status_code=201,
             summary="开一场新面试：创建会话并生成第一题。（需要登录）")
async def start(
        payload: InterviewCreate,
        current_user: User = Depends(get_current_user),
        db: AsyncSession = Depends(get_db),
) -> InterviewOut:
    """开一场新面试：创建会话并生成第一题。"""
    throttle.hit(f"interview:start:{current_user.id}", limit=10, window_sec=60.0)
    interview = await interview_service.start_interview(db, current_user.id, payload)
    return interview_service.serialize_interview(interview)


@router.post("/start", summary="流式开场：会前并发准备链 + 实时进度 + 首题流式输出（需要登录）")
async def stream_start(
        payload: InterviewCreate,
        current_user: User = Depends(get_current_user),
        db: AsyncSession = Depends(get_db),
):
    throttle.hit(f"interview:start:{current_user.id}", limit=10, window_sec=60.0)
    interview = await interview_service.create_interview_shell(db, current_user.id, payload)
    if not interview_service.claim_interview_stream(interview.id):
        raise InterviewBusyError()

    async def sse():
        try:
            async for chunk in interview_service.stream_start_interview(db, interview, payload):
                yield f"data: {json.dumps(chunk, ensure_ascii=False)}\n\n"
        finally:
            interview_service.release_interview_stream(interview.id)

    return StreamingResponse(sse(), media_type="text/event-stream")


@router.get("/{interview_id}", response_model=InterviewOut,
            summary="根据面试ID获取面试详情（需要登录）。")
async def read_interview(
        interview_id: int,
        current_user: User = Depends(get_current_user),
        db: AsyncSession = Depends(get_db)
) -> InterviewOut:
    """获取面试详情（需要登录）。"""
    interview = await interview_service.get_interview(db, interview_id, current_user.id)
    return interview_service.serialize_interview(interview)


@router.get("", response_model=list[InterviewSummaryOut],
            summary="获取用户所有面试会话（需要登录）。")
async def list_interviews(
        limit: int = 20,
        offset: int = 0,
        current_user: User = Depends(get_current_user),
        db: AsyncSession = Depends(get_db)
) -> list[InterviewSummaryOut]:
    """获取用户所有面试会话摘要（按时间倒序分页）。"""
    safe_limit = max(1, min(limit, 50))
    safe_offset = max(0, offset)
    return await interview_service.list_interviews(
        db, current_user.id, limit=safe_limit, offset=safe_offset
    )


@router.post("/{interview_id}/answer",
             summary="提交回答并获得面试官的追问（需要登录）。")
async def answer_interview(
        interview_id: int,
        payload: AnswerCreate,
        current_user: User = Depends(get_current_user),
        db: AsyncSession = Depends(get_db),
):
    """提交回答并获得面试官的追问（需要登录）。"""
    throttle.hit(f"interview:answer:{current_user.id}", limit=30, window_sec=60.0)
    interview = await interview_service.get_interview(db, interview_id, current_user.id)
    interview_service.assert_ongoing(interview)
    if not interview_service.claim_interview_stream(interview.id):
        raise InterviewBusyError()

    async def sse():
        try:
            async for chunk in interview_service.stream_answer(db, interview, payload.content):
                yield f"data: {json.dumps(chunk, ensure_ascii=False)}\n\n"
        finally:
            interview_service.release_interview_stream(interview.id)

    return StreamingResponse(sse(), media_type="text/event-stream")


@router.post("/{interview_id}/finish")
async def finish_interview(
        interview_id: int,
        current_user: User = Depends(get_current_user),
        db: AsyncSession = Depends(get_db),
) -> InterviewOut:
    """结束面试（需要登录）。"""
    interview = await interview_service.finish_interview(db, interview_id, current_user.id)
    return interview_service.serialize_interview(interview)


@router.get("/{interview_id}/report", response_model=ReviewReportOut,
            summary="获取复盘报告全量数据（需要登录）。")
async def read_interview_report(
        interview_id: int,
        current_user: User = Depends(get_current_user),
        db: AsyncSession = Depends(get_db),
) -> ReviewReportOut:
    return await interview_service.get_interview_report(db, interview_id, current_user.id)


@router.delete("/{interview_id}", summary="删除面试及其全部对话与 checkpoint 数据（需要登录）。")
async def remove_interview(
        interview_id: int,
        current_user: User = Depends(get_current_user),
        db: AsyncSession = Depends(get_db),
) -> dict[str, int]:
    deleted_id = await interview_service.delete_interview(db, interview_id, current_user.id)
    return {"deleted": deleted_id}

