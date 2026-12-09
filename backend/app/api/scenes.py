from fastapi import APIRouter

from app.core.scenes import scene_options
from app.schemas.scene import ScenesResponse

router = APIRouter(prefix="/scenes", tags=["场景"])


@router.get("", response_model=ScenesResponse, summary="获取全部面试场景展示配置")
async def list_scenes() -> ScenesResponse:
    """场景唯一事实源的公开只读出口（仅下发展示字段，不含提示词）。"""
    return ScenesResponse(scenes=scene_options())
