from __future__ import annotations

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage

from app.agents.base import BaseAgent
from app.core.prompt_guard import clip, wrap
from app.core.scenes import get_scene, normalize_difficulty, scene_dimensions, scene_round_meta


class InterviewerAgent(BaseAgent):
    """统一面试官 Agent：按场景与轮次动态注入人设，支持新题、追问与跨轮自然衔接。"""

    name = "interviewer"
    tier = "main"

    @staticmethod
    def build_system_prompt(
        *,
        scene_key: str = "job",
        round_key: str = "hr",
        target: str = "",
        position: str = "",
        topic: str = "",
        difficulty: str = "standard",
        ask_mode: str = "new",
        probe: dict | None = None,
        last_question: str = "",
        probe_block_text: str = "",
        current_question: str = "",
        prep_summary: str = "",
    ) -> str:
        scene = get_scene(scene_key)
        meta = scene_round_meta(scene["key"], round_key)
        dims = "、".join(scene_dimensions(scene["key"], round_key))
        diff_label = {"relaxed": "轻松", "standard": "标准", "intense": "高压"}.get(
            normalize_difficulty(difficulty), "标准"
        )
        extra = ""
        if meta.get("language") == "English":
            extra += "\n特别要求：本轮为英语口语测试，主提问一律使用英语。"
        if ask_mode == "next_round":
            extra += f"\n轮次切换：刚刚已切换到「{meta['label']}」，请用一句简短自然的开场语过渡并提出本轮核心问题。"
        if current_question and ask_mode != "followup":
            extra += f"\n本轮要问的题目（请自然地围绕它开口提问）：{clip(current_question, 400)}"
        if prep_summary:
            extra += f"\n会前准备背景参考：\n{prep_summary}"
        if probe_block_text:
            extra += f"\n{probe_block_text}"
        elif probe:
            extra += f"\n追问方向：{probe.get('focus', '')}；具体切入点：{probe.get('angle', '')}"

        return (
            f"你是一位{meta['role_name']}，正在进行「{scene['label']}」的「{meta['label']}」轮次。\n"
            f"面试难度：{diff_label}；本轮考察维度：{dims}。\n"
            f"目标单位：{clip(target or topic, 120) or '（未填写）'}；"
            f"方向/岗位：{clip(position or topic, 120) or '（未填写）'}。\n"
            "根据对话历史和对方最新回答继续面试：回答含糊或浅显就追问细节，"
            "回答扎实就换角度深入或提出新问题。"
            f"{extra}\n"
            "只输出面试官的下一句话，不要解释，不要复述对方回答。"
        )

    async def ask(
        self,
        *,
        scene_key: str,
        round_key: str,
        target: str,
        position: str,
        topic: str,
        difficulty: str,
        history: list[dict],
        ask_mode: str = "new",
        probe: dict | None = None,
        last_question: str = "",
        prep: dict | None = None,
        current_question: str = "",
    ) -> str:
        scene = get_scene(scene_key)
        probe_text = self.probe_block(probe, last_question) if ask_mode == "followup" else ""
        prep_summary = ""
        if prep:
            summary_parts = []
            if prep.get("resume_summary"):
                summary_parts.append(wrap(prep["resume_summary"], "材料亮点", max_chars=1200))
            if prep.get("company_intel"):
                overview = (prep["company_intel"] or {}).get("company_overview")
                if overview:
                    summary_parts.append(wrap(str(overview), "单位情报", max_chars=600))
            prep_summary = "\n".join(summary_parts)

        sys_prompt = self.build_system_prompt(
            scene_key=scene_key,
            round_key=round_key,
            target=target,
            position=position,
            topic=topic,
            difficulty=difficulty,
            ask_mode=ask_mode,
            probe=probe,
            last_question=last_question,
            probe_block_text=probe_text,
            current_question=current_question,
            prep_summary=prep_summary,
        )
        messages: list = [SystemMessage(content=sys_prompt)]
        for m in history:
            if m["role"] == "assistant":
                messages.append(AIMessage(content=m["content"]))
            else:
                messages.append(HumanMessage(content=wrap(m["content"], f"{scene['candidate_noun']}的回答")))
        if not history:
            messages.append(
                HumanMessage(content=f"请用{meta_lang_hint(scene_key, round_key)}自然开场并提出第一个问题。")
            )

        resp = await self.get_llm().ainvoke(messages)
        text = (resp.content or "").strip()
        if len(text) < 5:
            if current_question and ask_mode != "followup":
                return current_question
            meta = scene_round_meta(scene["key"], round_key)
            if meta.get("language") == "English":
                return "Could you please elaborate more on your previous answer with a concrete example?"
            return f"请结合具体实例，进一步展开说明你在「{meta['label']}」相关方面的思考。"
        return text


def meta_lang_hint(scene_key: str, round_key: str) -> str:
    meta = scene_round_meta(scene_key, round_key)
    return "英语" if meta.get("language") == "English" else "中文"
