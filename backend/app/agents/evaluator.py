from __future__ import annotations

from langchain_core.messages import SystemMessage

from app.agents.base import BaseAgent
from app.core.prompt_guard import clip, wrap
from app.core.scenes import get_scene, scene_dimensions, scene_round_label


def _auto_summary(dims: list[dict]) -> str:
    """模型未输出 summary 时的兜底：用最高分和最低分维度拼一句总评。"""
    if not dims:
        return ""
    top = max(dims, key=lambda d: d["score"])
    low = min(dims, key=lambda d: d["score"])
    if top is low:
        return f"{top['dimension']} {top['score']:.0f} 分"
    return f"最强项：{top['dimension']}（{top['score']:.0f}）· 待提升：{low['dimension']}（{low['score']:.0f}）"


class EvaluatorAgent(BaseAgent):
    """每题即时评估官：按当前场景与轮次配置的维度打分，过程只落库不下发。"""

    name = "evaluator"
    tier = "fast"

    PROMPT = """你是评估官。请对{who}在本轮的最新回答进行多维实时评分（每项 0-100），并给出简要评语。
输出 JSON：
{{
  "summary": "一句话总评，30 字以内，先肯定亮点再点出最该改的一处",
  "dimensions": [
    {{"dimension": "维度名", "score": 85, "comment": "十来字的简短评语"}}
  ]
}}

本轮：{round_label}（{round}）
应聘/报考方向：{topic}
题目：{question}
回答：{answer}
要求 dimensions 必须严格覆盖以下维度：{dims_list}"""

    async def evaluate(
        self,
        scene_key: str,
        round_key: str,
        question: str,
        answer: str,
        topic: str = "",
    ) -> dict:
        scene = get_scene(scene_key)
        dimensions = scene_dimensions(scene["key"], round_key) or ["综合表现"]
        prompt = self.PROMPT.format(
            who=scene["candidate_noun"],
            round=round_key,
            round_label=scene_round_label(scene["key"], round_key),
            topic=clip(topic, 120) or "（未指定）",
            question=clip(question, 500) or "（开场提问）",
            answer=wrap(answer, f"{scene['candidate_noun']}的回答"),
            dims_list="、".join(dimensions),
        )
        resp = await self.get_llm().ainvoke([SystemMessage(content=prompt)])
        data = self.parse_json(resp.content, None)

        if isinstance(data, dict):
            items = data.get("dimensions") or []
            summary = str(data.get("summary") or "").strip()
        elif isinstance(data, list):
            items = data
            summary = ""
        else:
            items = []
            summary = ""

        scored: list[dict] = []
        for dim in dimensions:
            matched = next(
                (it for it in items if isinstance(it, dict) and it.get("dimension") == dim),
                None,
            )
            if matched is None:
                scored.append({"dimension": dim, "score": 70.0, "comment": "本轮未充分考察此维度"})
                continue
            try:
                raw_score = float(matched.get("score", 70.0))
            except (TypeError, ValueError):
                raw_score = 70.0
            clamped = max(0.0, min(100.0, raw_score))
            comment = str(matched.get("comment") or "").strip() or "无评语"
            scored.append({"dimension": dim, "score": clamped, "comment": comment})

        if not summary:
            summary = _auto_summary(scored)

        return {
            "round": round_key,
            "question": question,
            "answer": answer,
            "summary": summary,
            "dimensions": scored,
        }
