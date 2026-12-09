from __future__ import annotations

import logging
from langchain_core.messages import SystemMessage

from app.agents.base import BaseAgent
from app.core.prompt_guard import wrap
from app.core.scenes import get_scene

logger = logging.getLogger(__name__)


class JDProfilerAgent(BaseAgent):
    """目标画像：求职场景分析 JD，考研场景分析专业方向与复试要求。"""

    name = "jd_profiler"
    tier = "main"

    async def run(self, *, scene_key: str, jd_text: str, position: str = "") -> dict:
        if not (jd_text or "").strip():
            return {"title": position or "", "interview_focus": {}}
        scene = get_scene(scene_key)
        prompt = scene["prep"]["spec_prompt"].format(
            spec_text=wrap(jd_text, "用户提交的目标描述")
        )
        resp = await self.get_llm().ainvoke([SystemMessage(content=prompt)])
        data = self.parse_json(resp.content, None)
        if isinstance(data, dict):
            if position and not data.get("title"):
                data["title"] = position
            return data
        logger.warning("目标画像未返回合法 JSON，回退为仅含标题的画像")
        return {"title": position or "", "interview_focus": {}}
