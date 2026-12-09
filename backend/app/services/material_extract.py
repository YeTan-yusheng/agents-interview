"""上传材料 → 纯文本：txt/md 直接解码；pdf 用 pypdf（线程池隔离）；图片走视觉模型 OCR。"""
from __future__ import annotations

import asyncio
import base64
import io

from langchain_core.messages import HumanMessage

from app.core import llm as llm_mod

MAX_BYTES = 10 * 1024 * 1024

_IMAGE_EXTS = (".png", ".jpg", ".jpeg", ".webp")

_IMG_PROMPT = (
    "你是文档 OCR 引擎。请逐字提取图片中的全部文字内容："
    "保持原有的段落与条目结构，不要翻译、不要总结、不要纠正错别字、"
    "不要添加任何解释或评论，只输出提取到的文字本身。"
    "若某处文字模糊无法辨认，用［无法辨认］占位，绝对不要猜测补全；"
    "若整张图没有文字，输出空字符串。"
)


async def extract_text(filename: str, content_type: str, data: bytes) -> str:
    """按文件类型路由到对应提取方式，返回纯文本。"""
    if len(data) > MAX_BYTES:
        raise ValueError("文件超过 10MB 上限，请压缩后再上传")

    name = (filename or "").lower()
    ct = (content_type or "").lower()

    if ct.startswith("image/") or name.endswith(_IMAGE_EXTS):
        return await _from_image(data, ct or "image/png")
    if ct == "application/pdf" or name.endswith(".pdf"):
        return await asyncio.to_thread(_from_pdf, data)
    return _from_text(data)


async def _from_image(data: bytes, mime: str) -> str:
    b64 = base64.b64encode(data).decode("ascii")
    uri = f"data:{mime};base64,{b64}"
    msg = HumanMessage(
        content=[
            {"type": "text", "text": _IMG_PROMPT},
            {"type": "image_url", "image_url": {"url": uri}},
        ]
    )
    resp = await llm_mod.get_vision_model().ainvoke([msg])
    return (resp.content or "").strip()


def _from_pdf(data: bytes) -> str:
    from pypdf import PdfReader

    try:
        reader = PdfReader(io.BytesIO(data))
        pages = [(page.extract_text() or "") for page in reader.pages]
    except Exception as exc:
        raise ValueError("PDF 文件损坏或无法解析，请检查后重试") from exc

    text = "\n".join(p for p in pages if p).strip()
    if not text:
        raise ValueError(
            "该 PDF 没有可提取的文字层（通常是扫描件或纯图片 PDF），请截图后以图片方式上传"
        )
    return text


def _from_text(data: bytes) -> str:
    for enc in ("utf-8", "gbk"):
        try:
            return data.decode(enc).strip()
        except UnicodeDecodeError:
            continue
    raise ValueError("无法识别文件编码，请另存为 UTF-8 的 .txt / .md 后重试")
