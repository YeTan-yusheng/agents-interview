from langchain_openai import ChatOpenAI

from app.core.config import settings

_model = None
_fast_model = None
_vision_model = None


def get_model() -> ChatOpenAI:
    """主力模型：提问、追问、复盘等对生成质量要求高的调用。"""
    global _model
    if _model is None:
        _model = ChatOpenAI(
            model=settings.llm_model,
            api_key=settings.llm_api_key,
            base_url=settings.llm_base_url,
            temperature=0.7,
            timeout=settings.llm_timeout,
            max_retries=settings.llm_max_retries,
        )
    return _model


def get_fast_model() -> ChatOpenAI:
    """快模型：评分、路由等高频结构化判断调用（未单独配置时回落主力模型）。"""
    global _fast_model
    if _fast_model is None:
        _fast_model = ChatOpenAI(
            model=settings.llm_fast_model or settings.llm_model,
            api_key=settings.llm_api_key,
            base_url=settings.llm_base_url,
            temperature=0.3,
            timeout=settings.llm_timeout,
            max_retries=settings.llm_max_retries,
        )
    return _fast_model


def get_vision_model() -> ChatOpenAI:
    """视觉模型：用于图片版简历/JD OCR 提取（未单独配置时回落主力模型）。"""
    global _vision_model
    if _vision_model is None:
        _vision_model = ChatOpenAI(
            model=settings.llm_vision_model or settings.llm_model,
            api_key=settings.llm_api_key,
            base_url=settings.llm_base_url,
            temperature=0.1,
            timeout=settings.llm_timeout,
            max_retries=settings.llm_max_retries,
        )
    return _vision_model
