from __future__ import annotations

import logging
from langchain_core.messages import SystemMessage

from app.agents.base import BaseAgent
from app.core.prompt_guard import wrap
from app.core.scenes import get_scene

logger = logging.getLogger(__name__)


class ResumeDiggerAgent(BaseAgent):
    """个人材料深挖：求职场景读简历，考研场景读个人陈述。"""

    name = "resume_digger"
    tier = "main"

    async def run(self, *, scene_key: str, resume_text: str) -> dict:
        if not (resume_text or "").strip():
            return {
                "basic_info": {},
                "highlights": [],
                "gaps": [],
                "project_stories": [],
                "selling_points": [],
                "concerns": [],
            }
        scene = get_scene(scene_key)
        prompt = scene["prep"]["profile_prompt"].format(
            profile_text=wrap(resume_text, "候选人提交的个人材料")
        )
        resp = await self.get_llm().ainvoke([SystemMessage(content=prompt)])
        data = self.parse_json(resp.content, None)
        if isinstance(data, dict):
            return data
        logger.warning("个人材料深挖未返回合法 JSON，回退为空画像")
        return {
            "basic_info": {},
            "highlights": [],
            "gaps": [],
            "project_stories": [],
            "selling_points": [],
            "concerns": [],
        }
