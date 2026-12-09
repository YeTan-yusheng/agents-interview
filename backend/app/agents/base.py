from __future__ import annotations

import json
import logging
import re
from typing import Any

from app.core import llm as llm_mod

logger = logging.getLogger(__name__)


class BaseAgent:
    """所有面试 Agent 的基类：提供主/快模型路由、三层 JSON 兜底与追问指令块。"""

    name: str = "base"
    tier: str = "main"  # "main" | "fast"

    def get_llm(self):
        if self.tier == "fast":
            return llm_mod.get_fast_model()
        return llm_mod.get_model()

    @staticmethod
    def parse_json(text: Any, default=None):
        """从 LLM 输出中提取 JSON；解析失败时返回 default，绝不向上抛异常。"""
        if not isinstance(text, str) or not text.strip():
            return default
        content = text.strip()

        fence = re.search(r"```(?:json)?\s*(.*?)```", content, re.S)
        if fence:
            content = fence.group(1).strip()

        try:
            return json.loads(content)
        except Exception:
            pass

        for pattern in (r"\{.*\}", r"\[.*\]"):
            block = re.search(pattern, content, re.S)
            if not block:
                continue
            try:
                return json.loads(block.group(0))
            except Exception:
                continue

        logger.warning("LLM 输出无法解析为 JSON，已降级处理：%s", content[:150])
        return default

    def probe_block(self, probe: dict | None, question: str | None = None) -> str:
        """追问模式下注入给面试官的深挖指令；非追问时返回空串。"""
        if not probe:
            return ""
        focus = probe.get("focus") or "（未指定）"
        angle = probe.get("angle") or "顺着他刚才的回答继续深挖"
        return (
            "\n【这一轮是追问，不是新题】\n"
            f"刚才问的原题：{question or '（见对话历史最后一道题）'}\n"
            f"要挖的方向：{focus}\n"
            f"具体挖哪一点：{angle}\n"
            "要求：只针对对方刚才那句回答往下钻，不许换话题、不许复述原题、"
            "不许说「我们换一个问题」这类话。直接说出你追问的那一句。\n"
        )
