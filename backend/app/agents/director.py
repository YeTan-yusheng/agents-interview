from __future__ import annotations

import logging
from langchain_core.messages import SystemMessage

from app.agents.base import BaseAgent
from app.core.prompt_guard import clip, wrap
from app.core.scenes import get_scene, next_round, normalize_difficulty, scene_round_label

logger = logging.getLogger(__name__)

DIFFICULTY_PROFILES = {
    "relaxed": {
        "label": "轻松",
        "min_questions": 2,
        "max_questions": 3,
        "hard_cap": 2,
        "stop_signals": 1,
        "probe_rule": (
            "胃口很低：只有回答完全空泛、跑题或短到没有信息量时才追问。\n"
            "只要对方讲出了具体做法或具体数据，就放过他、换下一题。"
        ),
        "tone": "语气友好，像在聊天，给对方台阶下",
    },
    "standard": {
        "label": "标准",
        "min_questions": 2,
        "max_questions": 4,
        "hard_cap": 3,
        "stop_signals": 3,
        "probe_rule": (
            "胃口中等：出现可深挖的点就追一层——提到技术却没讲原理与取舍、\n"
            "提到经历却没讲动机与结果、给的数字说不清来源。\n"
            "但「具体做法 + 数据 + 权衡或反思」三者齐了就必须换题。"
        ),
        "tone": "贴近真实面试，追问适可而止",
    },
    "intense": {
        "label": "高压",
        "min_questions": 3,
        "max_questions": 5,
        "hard_cap": 5,
        "stop_signals": None,
        "probe_rule": (
            "胃口很高：穷追不舍，主动质疑回答中最软的那一处——替代方案、\n"
            "指标来源、失败案例、个人真实贡献。\n"
            "哪怕回答看起来完整，也要挑一点继续压。"
        ),
        "tone": "可连续追问、直接质疑，制造适度压力",
    },
}

CLEAR_ENOUGH = 78
_VALID_ACTIONS = ("followup", "next_question", "next_round", "finish")


class DirectorAgent(BaseAgent):
    """导演路由 Agent：LLM 判断实质内容信号，代码侧按强度硬把关停追问与切轮。"""

    name = "director"
    tier = "fast"

    PROMPT = """你是面试导演 Agent，负责决定下一步动作。

【当前状态】
本场轮次：{rounds_list}
当前轮次：{round_label}（{round}）
面试强度：{difficulty_label}
本轮已问新题 {asked_in_round} 道（本轮建议最少 {min_questions} 道、最多 {max_questions} 道）
当前题目：{question}
本题已追问 {followup_count} 次（同题硬上限 {hard_cap} 次）

【{who}最新回答】
{answer}

【评估官刚给出的评分】
{score_text}

【可选动作】
- followup: 顺着当前这道题继续挖（不消耗新题）
- next_question: 换一道本轮新题
- next_round: 本轮足够了，进入下一轮
- finish: 全部轮次结束，收尾出总评

【第一步 · 判断回答里有没有实质内容】
  has_practice: 讲了具体做法、方案或步骤
  has_data: 给了具体数据、规模、指标或结果
  has_tradeoff: 讲了权衡、取舍、踩过的坑或反思

【第二步 · 强度要求】
{probe_rule}
{probe_hint}
语气基调：{tone}

请只输出 JSON：
{{"has_practice": true|false, "has_data": true|false, "has_tradeoff": true|false, "action": "followup|next_question|next_round|finish", "reason": "一句话理由", "focus": "技术深度|项目细节|个人情况|动机|行为|澄清|无", "angle": "具体追问方向，只有 followup 才填"}}"""

    @staticmethod
    def _format_score(latest_score: dict | None) -> str:
        if not latest_score:
            return "（暂无评分）"
        dims = latest_score.get("dimensions") or []
        dims_str = " / ".join(f"{d['dimension']} {float(d['score']):.0f}" for d in dims)
        low = [d["dimension"] for d in dims if float(d["score"]) < 65]
        tail = f"\n偏低维度：{'、'.join(low)}" if low else ""
        return f"{dims_str}\n总评：{latest_score.get('summary', '')}{tail}"

    async def decide(
        self,
        *,
        scene_key: str,
        current_round: str,
        picked_rounds: list[str],
        difficulty: str,
        asked_in_round: int,
        followup_count: int,
        question: str,
        answer: str,
        latest_score: dict | None,
    ) -> dict:
        diff_key = normalize_difficulty(difficulty)
        profile = DIFFICULTY_PROFILES[diff_key]
        scene = get_scene(scene_key)

        prompt = self.PROMPT.format(
            rounds_list=" → ".join(scene_round_label(scene["key"], r) for r in picked_rounds),
            round_label=scene_round_label(scene["key"], current_round),
            round=current_round,
            difficulty_label=profile["label"],
            asked_in_round=asked_in_round,
            min_questions=profile["min_questions"],
            max_questions=profile["max_questions"],
            question=clip(question, 500) or "（未知）",
            followup_count=followup_count,
            hard_cap=profile["hard_cap"],
            who=scene["candidate_noun"],
            answer=wrap(answer, f"{scene['candidate_noun']}的回答")
            if (answer or "").strip()
            else f"（{scene['candidate_noun']}没有实质回答）",
            score_text=self._format_score(latest_score),
            probe_rule=profile["probe_rule"],
            probe_hint=scene["director_hint"],
            tone=profile["tone"],
        )

        resp = await self.get_llm().ainvoke([SystemMessage(content=prompt)])
        raw = self.parse_json(resp.content, None)
        if not isinstance(raw, dict) or raw.get("action") not in _VALID_ACTIONS:
            logger.warning("导演输出非法或不可解析，回退 next_question：%s", str(resp.content)[:160])
            decision = {
                "has_practice": False,
                "has_data": False,
                "has_tradeoff": False,
                "action": "next_question",
                "reason": "决策解析失败，保守换题",
                "focus": "无",
                "angle": "",
            }
        else:
            decision = {
                "has_practice": bool(raw.get("has_practice")),
                "has_data": bool(raw.get("has_data")),
                "has_tradeoff": bool(raw.get("has_tradeoff")),
                "action": raw["action"],
                "reason": str(raw.get("reason") or ""),
                "focus": str(raw.get("focus") or "无"),
                "angle": str(raw.get("angle") or ""),
            }

        # --- 代码侧硬约束 1 & 2：追问安全网 + 实质内容停止策略 ---
        if decision["action"] == "followup":
            if followup_count >= profile["hard_cap"]:
                decision["action"] = "next_question"
                decision["reason"] = f"同题追问已达上限 {profile['hard_cap']} 次，强制换题"
            else:
                need = profile["stop_signals"]
                if need is not None:
                    sig_count = sum(
                        1 for k in ("has_practice", "has_data", "has_tradeoff") if decision[k]
                    )
                    dims = (latest_score or {}).get("dimensions") or []
                    lowest = min((float(d["score"]) for d in dims), default=None)
                    if sig_count >= need:
                        decision["action"] = "next_question"
                        decision["reason"] = (
                            f"回答已含 {sig_count} 项实质内容，{profile['label']}模式达标换题"
                        )
                    elif lowest is not None and lowest >= CLEAR_ENOUGH:
                        decision["action"] = "next_question"
                        decision["reason"] = f"各维度均不低于 {CLEAR_ENOUGH} 分，已足够判断，换题"

        # --- 代码侧硬约束 3：单轮题数达上限，推进切轮 ---
        if decision["action"] == "next_question" and asked_in_round >= profile["max_questions"]:
            decision["action"] = "next_round"
            decision["reason"] = f"本轮已问满 {profile['max_questions']} 道新题，推进下一轮"

        # --- 代码侧硬约束 4：已是本场最后一轮则直接收尾 ---
        if decision["action"] == "next_round" and next_round(scene["key"], current_round, picked_rounds) is None:
            decision["action"] = "finish"
            decision["reason"] = "本场最后一轮已结束，进入总评"

        return decision
