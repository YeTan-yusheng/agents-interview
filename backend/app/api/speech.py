from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field

from app.api.deps import get_current_user
from app.core import throttle
from app.models.user import User
from app.services.speech import speech_enabled, synthesize, transcribe

router = APIRouter(prefix="/speech", tags=["语音"])

_MAX_AUDIO_BYTES = 10 * 1024 * 1024


class SynthesizeRequest(BaseModel):
    text: str = Field(min_length=1, max_length=2000)
    scene: str | None = Field(default=None, max_length=32)
    round: str | None = Field(default=None, max_length=32)
    voice: str | None = Field(default=None, max_length=64)


@router.get("/status", summary="查询语音服务是否已启用")
async def speech_status() -> dict[str, bool]:
    return {"enabled": speech_enabled()}


@router.post("/synthesize", summary="将面试官提问合成为语音 WAV（需要登录）")
async def speech_synthesize(
    req: SynthesizeRequest,
    current_user: User = Depends(get_current_user),
):
    throttle.hit(f"tts:{current_user.id}", limit=30)
    audio = await synthesize(req.text, scene=req.scene, round_=req.round, voice=req.voice)
    return Response(content=audio, media_type="audio/wav")


@router.post("/transcribe", summary="将候选人录音转写为文本（需要登录）")
async def speech_transcribe(
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
) -> dict[str, str]:
    throttle.hit(f"asr:{current_user.id}", limit=20)
    size = getattr(file, "size", None)
    if size is not None and size > _MAX_AUDIO_BYTES:
        raise HTTPException(status_code=413, detail="音频过大，请控制在 10MB 以内")
    audio = await file.read()
    if len(audio) > _MAX_AUDIO_BYTES:
        raise HTTPException(status_code=413, detail="音频过大，请控制在 10MB 以内")
    text = await transcribe(audio, file.filename or "audio.wav", file.content_type)
    return {"text": text}
