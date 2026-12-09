from __future__ import annotations

import asyncio
import logging
import uuid
from langchain_core.messages import SystemMessage

from app.agents.base import BaseAgent
from app.core.progress import named_run
from app.core.prompt_guard import clip, wrap, wrap_json
from app.core.scenes import get_scene, session_rounds

logger = logging.getLogger(__name__)


class QuestionBankGeneratorAgent(BaseAgent):
    """题库生成：按选中轮次并发调用，单轮失败不连累其余轮次。"""

    name = "question_bank_generator"
    tier = "main"

    async def generate(
        self,
        *,
        scene_key: str,
        picked_rounds: list[str] | None,
        resume_summary: str,
        jd_profile: dict,
        company_intel: dict,
    ) -> list[dict]:
        scene = get_scene(scene_key)
        rounds = session_rounds(scene["key"], picked_rounds)
        batches = await asyncio.gather(
            *(
                self._gen_round(scene, rnd, resume_summary, jd_profile, company_intel)
                for rnd in rounds
            )
        )
        return [q for batch in batches for q in batch]

    async def _gen_round(
        self, scene: dict, rnd: str, profile_summary: str, spec: dict, intel: dict
    ) -> list[dict]:
        meta = scene["round_meta"][rnd]
        focus = (spec or {}).get("interview_focus") or {}
        round_focus = focus.get(rnd) or "（见目标画像）"
        if isinstance(round_focus, list):
            round_focus = "、".join(str(x) for x in round_focus)

        prompt = scene["prep"]["qbank_prompt"].format(
            round=rnd,
            round_label=meta["label"],
            round_focus=clip(str(round_focus), 1500),
            qbank_hint=meta.get("qbank_hint", ""),
            profile_summary=wrap(profile_summary or "（材料不足）", "候选人材料摘要"),
            spec=wrap_json(spec, "目标画像"),
            intel=wrap_json(intel, "检索情报"),
        )
        resp = await named_run(
            f"prep:qbank:{rnd}",
            lambda: self.get_llm().ainvoke([SystemMessage(content=prompt)]),
        )
        raw = self.parse_json(resp.content, None)
        if isinstance(raw, dict):
            raw = raw.get("questions") or []
        if not isinstance(raw, list):
            logger.warning("题库生成失败（%s / %s），本轮无题", scene["key"], rnd)
            return []

        items: list[dict] = []
        for item in raw:
            if not isinstance(item, dict) or not item.get("question"):
                continue
            items.append(
                {
                    "id": str(uuid.uuid4()),
                    "round": rnd,
                    "question": str(item["question"]).strip(),
                    "intent": str(item.get("intent") or "").strip(),
                    "suggested_followups": list(item.get("suggested_followups") or []),
                    "asked": False,
                    "followup_count": 0,
                }
            )
        return items
