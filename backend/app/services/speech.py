"""阿里云百炼语音服务（ASR 录音转写 + TTS 语音合成），未配置 Key 自动降级为纯文字模式。"""
from __future__ import annotations

import asyncio
import base64
import logging
import struct

import httpx
from fastapi import HTTPException

from app.core.config import settings
from app.core.scenes import scene_language, scene_voice

logger = logging.getLogger(__name__)

_MAX_TTS_CHARS = 1500
_MAX_AUDIO_BYTES = 10 * 1024 * 1024

_MIME_BY_EXT = {
    ".wav": "audio/wav",
    ".mp3": "audio/mpeg",
    ".webm": "audio/webm",
    ".ogg": "audio/ogg",
    ".m4a": "audio/mp4",
    ".mp4": "audio/mp4",
    ".amr": "audio/amr",
}

_ASR_SYSTEM = (
    "你是语音转写引擎（ASR）。你的唯一任务是逐字写出音频里说出的每一个字。"
    "严禁回答、延伸、解释、翻译、总结或改写音频内容。"
    "即使音频里是一个问题，你也只把它原样写下来，绝对不许作答。"
    "听不清的地方宁可跳过，也不要猜测或补充。"
    "只输出转写文本本身。"
)

_http_client: httpx.AsyncClient | None = None
_http_loop: asyncio.AbstractEventLoop | None = None


def _get_http_client() -> httpx.AsyncClient:
    global _http_client, _http_loop
    loop = asyncio.get_running_loop()
    if _http_client is None or _http_client.is_closed or _http_loop is not loop:
        _http_client = httpx.AsyncClient(timeout=90)
        _http_loop = loop
    return _http_client


async def close_speech_client() -> None:
    global _http_client, _http_loop
    if _http_client is not None and not _http_client.is_closed:
        await _http_client.aclose()
    _http_client = None
    _http_loop = None


def speech_enabled() -> bool:
    """未配置语音 Key 时降级为纯文字模式，不影响主链路。"""
    return bool((settings.speech_api_key or "").strip())


def resolve_voice_and_language(
    scene: str | None = None,
    round_: str | None = None,
    voice: str | None = None,
) -> tuple[str, str]:
    """按场景与轮次解析音色与语种（考研英语口语轮自动切 English）。"""
    resolved_voice = (voice or "").strip() or scene_voice(scene, round_ or "")
    resolved_lang = scene_language(scene, round_ or "")
    return resolved_voice, resolved_lang


def _guess_mime(filename: str) -> str:
    if not filename or "." not in filename:
        return "audio/wav"
    ext = filename[filename.rfind("."):].lower()
    return _MIME_BY_EXT.get(ext, "audio/wav")


def _normalize_wav(data: bytes) -> bytes:
    """回填流式 TTS 返回的 WAV 头占位长度（0x7fffffff -> 真实字节数）。"""
    if len(data) < 44 or data[:4] != b"RIFF" or data[8:12] != b"WAVE":
        return data

    buf = bytearray(data)
    struct.pack_into("<I", buf, 4, len(buf) - 8)

    i = 12
    while i + 8 <= len(buf):
        chunk_id = bytes(buf[i : i + 4])
        size = struct.unpack_from("<I", buf, i + 4)[0]
        if chunk_id == b"data":
            real = len(buf) - (i + 8)
            if size != real:
                struct.pack_into("<I", buf, i + 4, real)
            break
        if size <= 0 or i + 8 + size > len(buf):
            break
        i += 8 + size

    return bytes(buf)


def _extract_text(message) -> str:
    content = message.get("content") if isinstance(message, dict) else None
    if isinstance(content, str):
        return content.strip()
    if isinstance(content, list):
        parts = []
        for item in content:
            if isinstance(item, dict) and item.get("text"):
                parts.append(item["text"])
            elif isinstance(item, str):
                parts.append(item)
        return "".join(parts).strip()
    return ""


async def transcribe(
    audio_bytes: bytes,
    filename: str = "audio.wav",
    mime_type: str | None = None,
) -> str:
    """把录音转成文字。"""
    if not speech_enabled():
        raise HTTPException(status_code=501, detail="未配置语音 Key，请使用文字模式")
    if not audio_bytes:
        return ""
    if len(audio_bytes) > _MAX_AUDIO_BYTES:
        raise HTTPException(status_code=413, detail="音频过大，请控制在 10MB 以内")

    if mime_type and mime_type.startswith("video/"):
        mime_type = "audio/" + mime_type.split("/", 1)[1]

    mime = mime_type or _guess_mime(filename)
    b64 = base64.b64encode(audio_bytes).decode("ascii")
    url = f"{settings.speech_base_url.rstrip('/')}/chat/completions"
    payload = {
        "model": settings.asr_model,
        "messages": [
            {"role": "system", "content": _ASR_SYSTEM},
            {
                "role": "user",
                "content": [
                    {"type": "input_audio", "input_audio": {"data": f"data:{mime};base64,{b64}"}}
                ],
            },
        ],
        "temperature": 0,
    }
    headers = {
        "Authorization": f"Bearer {settings.speech_api_key}",
        "Content-Type": "application/json",
    }

    client = _get_http_client()
    try:
        resp = await client.post(url, headers=headers, json=payload)
    except httpx.HTTPError as exc:
        logger.warning("ASR 网络异常：%s", exc)
        raise HTTPException(status_code=502, detail="语音识别服务连接超时，请稍后重试")

    if resp.status_code >= 400:
        logger.error("ASR 调用失败 status=%s body=%s", resp.status_code, resp.text[:300])
        raise HTTPException(status_code=502, detail="语音识别失败，请稍后重试")

    try:
        choices = resp.json().get("choices") or []
        message = choices[0].get("message", {}) if choices else {}
        return _extract_text(message)
    except Exception as exc:
        logger.error("解析 ASR 响应失败：%s", exc)
        raise HTTPException(status_code=502, detail="语音识别返回格式异常")


async def synthesize(
    text: str,
    *,
    scene: str | None = None,
    round_: str | None = None,
    voice: str | None = None,
) -> bytes:
    """文字转语音，返回 WAV 音频字节。"""
    if not speech_enabled():
        raise HTTPException(status_code=501, detail="未配置语音 Key，请使用文字模式")

    clean = (text or "").strip()
    if not clean:
        raise HTTPException(status_code=400, detail="待合成文本为空")
    if len(clean) > _MAX_TTS_CHARS:
        clean = clean[:_MAX_TTS_CHARS]

    resolved_voice, resolved_lang = resolve_voice_and_language(scene, round_, voice)
    url = "https://dashscope.aliyuncs.com/api/v1/services/aigc/multimodal-generation/generation"
    payload = {
        "model": settings.tts_model,
        "input": {"text": clean, "voice": resolved_voice, "language_type": resolved_lang},
    }
    headers = {
        "Authorization": f"Bearer {settings.speech_api_key}",
        "Content-Type": "application/json",
    }

    client = _get_http_client()
    try:
        resp = await client.post(url, headers=headers, json=payload)
    except httpx.HTTPError as exc:
        logger.warning("TTS 网络异常：%s", exc)
        raise HTTPException(status_code=502, detail="语音合成服务连接超时，请稍后重试")

    if resp.status_code >= 400:
        logger.error("TTS 调用失败 status=%s body=%s", resp.status_code, resp.text[:300])
        raise HTTPException(status_code=502, detail="语音合成失败，请稍后重试")

    body = resp.json()
    audio = (body.get("output") or {}).get("audio") or {}
    audio_url = audio.get("url")
    inline = audio.get("data")

    if inline:
        try:
            b64 = inline.split(",", 1)[1] if "," in inline else inline
            return _normalize_wav(base64.b64decode(b64))
        except Exception as exc:
            logger.warning("内嵌音频解码失败，回退 URL 下载：%s", exc)
    if not audio_url:
        raise HTTPException(status_code=502, detail="语音合成返回内容为空")

    try:
        media = await client.get(audio_url)
    except httpx.HTTPError as exc:
        logger.warning("TTS 音频下载异常：%s", exc)
        raise HTTPException(status_code=502, detail="下载合成音频超时，请稍后重试")

    if media.status_code >= 400 or not media.content:
        raise HTTPException(status_code=502, detail="下载合成音频失败")
    return _normalize_wav(media.content)
