import logging
from fastapi import APIRouter, Depends, File, HTTPException, UploadFile

from app.api.deps import get_current_user
from app.core import throttle
from app.models.user import User
from app.services.material_extract import MAX_BYTES, extract_text

router = APIRouter(prefix="/material", tags=["材料"])
logger = logging.getLogger(__name__)


async def _read_upload_capped(file: UploadFile) -> bytes:
    size = getattr(file, "size", None)
    if size is not None and size > MAX_BYTES:
        raise HTTPException(status_code=413, detail="文件过大，请控制在 10MB 以内")
    data = await file.read()
    if len(data) > MAX_BYTES:
        raise HTTPException(status_code=413, detail="文件过大，请控制在 10MB 以内")
    return data


@router.post("/extract", summary="上传简历 / JD 文件并提取纯文本（需要登录）")
async def material_extract(
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
) -> dict:
    throttle.hit(f"material:extract:{current_user.id}", limit=15, window_sec=60.0)
    data = await _read_upload_capped(file)
    try:
        text = await extract_text(file.filename or "", file.content_type or "", data)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception:
        logger.exception("材料解析失败 user_id=%s filename=%s", current_user.id, file.filename)
        raise HTTPException(status_code=500, detail="文件解析失败，请稍后重试或换一种格式")
    return {"text": text, "chars": len(text)}
