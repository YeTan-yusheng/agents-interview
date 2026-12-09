from __future__ import annotations

import asyncio
import logging
from langchain_core.messages import SystemMessage

from app.agents.base import BaseAgent
from app.core.prompt_guard import clip, wrap
from app.core.scenes import get_scene
from app.services.search import cached_search

logger = logging.getLogger(__name__)


class IntelResearcherAgent(BaseAgent):
    """会前情报调研：并发检索单位/院校公开信息并结构化汇总。"""

    name = "intel_researcher"
    tier = "main"

    async def run(self, *, scene_key: str, target: str, position: str = "") -> dict:
        scene = get_scene(scene_key)
        queries = scene["prep"]["intel_queries"](target, position)
        batches = await asyncio.gather(*(cached_search(q, limit=5) for q in queries))
        all_results = [item for sub in batches for item in sub]

        context = "\n".join([f"- {r['title']}: {r['snippet']}" for r in all_results])
        prompt = scene["prep"]["intel_prompt"].format(
            target=clip(target, 200),
            position=clip(position, 200),
            context=wrap(
                context or "（本次没有检索到结果，请基于公开常识给出保守描述，并明确标注不确定）",
                "联网检索结果",
            ),
        )
        resp = await self.get_llm().ainvoke([SystemMessage(content=prompt)])
        data = self.parse_json(resp.content, None)
        if isinstance(data, dict):
            return data
        logger.warning("情报汇总未返回合法 JSON，回退为空情报")
        return {
            "company_overview": "",
            "business_lines": [],
            "recent_news": [],
            "culture_values": [],
            "interview_tips": [],
            "risk_points": [],
        }
