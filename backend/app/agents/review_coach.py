from __future__ import annotations

import json
import logging
from collections import defaultdict
from datetime import datetime

from langchain_core.messages import SystemMessage

from app.agents.base import BaseAgent
from app.core.prompt_guard import wrap
from app.core.scenes import get_scene, scene_round_label

logger = logging.getLogger(__name__)

DIFFICULTY_NAMES = {"relaxed": "轻松", "standard": "标准", "intense": "高压"}


class ReviewCoachAgent(BaseAgent):
    """复盘教练 Agent：汇总各轮多维评分、能力雷达、优短板、30 天改进计划与 Markdown 报告。"""

    name = "review_coach"
    tier = "main"

    async def generate(
        self,
        *,
        scene_key: str,
        company: str,
        position: str,
        topic: str,
        difficulty: str,
        history: list[dict],
        scores: list[dict],
        is_early_exit: bool = False,
    ) -> dict:
        scene = get_scene(scene_key)
        round_scores: dict[str, list[dict]] = defaultdict(list)
        for item in scores or []:
            rnd = str(item.get("round") or scene["rounds"][0])
            round_scores[rnd].append(item)

        ordered_rounds = list(dict.fromkeys(list(scene["rounds"]) + list(round_scores.keys())))

        round_summaries: list[dict] = []
        radar: dict[str, float] = {}
        for rnd in ordered_rounds:
            items = round_scores.get(rnd, [])
            if not items:
                continue
            dims_bucket: dict[str, list[float]] = defaultdict(list)
            for it in items:
                for d in it.get("dimensions") or []:
                    dims_bucket[str(d["dimension"])].append(float(d["score"]))
            avg_dims = [
                {
                    "dimension": dim_name,
                    "score": round(sum(vals) / len(vals), 1),
                    "comment": f"{len(vals)} 题平均",
                }
                for dim_name, vals in dims_bucket.items()
            ]
            round_summaries.append(
                {
                    "round": rnd,
                    "dimensions": avg_dims,
                    "summary": f"{scene_round_label(scene['key'], rnd)} 综合表现",
                }
            )
            for d in avg_dims:
                radar[d["dimension"]] = d["score"]

        all_dim_scores = [d["score"] for rs in round_summaries for d in rs["dimensions"]]
        total_score = round(sum(all_dim_scores) / len(all_dim_scores), 2) if all_dim_scores else 0.0

        answer_count = sum(1 for m in (history or []) if m.get("role") == "user")
        if not scores:
            plan = [
                "第1周：本场尚未产生有效作答记录，建议先完成至少 1 轮（3～5 题）模拟作答。",
                "第1周：梳理目标单位与岗位核心要求，准备好 2 个可讲清细节的核心经历。",
                "第2周：围绕高频基础题做限时口头作答，并用录音回听自查表达结构。",
                "第3周：针对追问薄弱点补充具体数据、工程权衡与事后反思。",
                "第4周：完整走完一轮或多轮模拟面试，生成复盘报告对比前后提升。",
            ]
        else:
            plan = await self._build_plan(scene, round_summaries, history)

        highs, lows = self._split_dims(radar)
        labels = scene["review"]["report_labels"]
        target_name = company or topic or "—"
        pos_name = position or "—"
        meta = {
            "company": target_name,
            "position": pos_name,
            "scene": scene["key"],
            "difficulty": difficulty or "standard",
            "rounds_done": [rs["round"] for rs in round_summaries],
            "is_early_exit": is_early_exit,
            "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
            "answer_count": answer_count,
        }
        markdown = self._build_markdown(
            scene=scene,
            labels=labels,
            meta=meta,
            round_summaries=round_summaries,
            radar=radar,
            total=total_score,
            plan=plan,
            highs=highs,
            lows=lows,
        )

        if not scores:
            summary_text = "本场尚无有效作答，建议至少完成一轮问答后再生成复盘诊断。"
        else:
            high_txt = f"表现突出：{'、'.join(highs)}" if highs else ""
            low_txt = f"重点补强：{'、'.join(lows)}" if lows else ""
            parts = [f"综合得分 {total_score:.1f} 分（共答 {answer_count} 题）"]
            if high_txt:
                parts.append(high_txt)
            if low_txt:
                parts.append(low_txt)
            summary_text = "；".join(parts) + "。"

        return {
            "total_score": total_score,
            "radar": radar,
            "round_summaries": round_summaries,
            "improvement_plan": plan,
            "markdown": markdown,
            "highlights": highs,
            "weaknesses": lows,
            "summary_text": summary_text,
            **meta,
        }

    async def _build_plan(self, scene: dict, round_summaries: list[dict], history: list[dict]) -> list[str]:
        score_payload = [
            {
                "round": scene_round_label(scene["key"], rs["round"]),
                "dimensions": [{"d": d["dimension"], "s": round(d["score"], 1)} for d in rs["dimensions"]],
            }
            for rs in round_summaries
        ]
        convo = "\n".join(
            f"{m.get('role', '')}: {str(m.get('content') or '')[:120]}"
            for m in (history or [])[-30:]
        )
        prompt = f"""你是复盘教练。请根据以下{scene['scene_noun']}评分和对话记录，给出 30 天改进计划。

评分：{json.dumps(score_payload, ensure_ascii=False)}

对话摘要：{wrap(convo, "面试对话记录")}

要求：
0. 这是{scene['scene_noun']}场景，计划必须贴合这个场景：{scene['review']['plan_hint']}
1. 恰好 5 条，周次依次固定为 第1周、第1周、第2周、第3周、第4周，不要自创周次
2. 递进关系：第1周两条用来补最致命的短板（一条攻技术/业务，一条补表达与结构）；
   第2周做针对训练；第3周做实战模拟；第4周做验收与复盘
3. 每条以「第X周：」开头，写清具体做什么，不要写「多练习」这类空话
4. 每条控制在 45 字以内
5. 只输出 JSON 数组：["第1周：...", "第1周：...", "第2周：...", "第3周：...", "第4周：..."]"""

        resp = await self.get_llm().ainvoke([SystemMessage(content=prompt)])
        raw = self.parse_json(resp.content, None)
        if isinstance(raw, list):
            cleaned = [str(x).strip() for x in raw if str(x).strip()]
            if cleaned:
                return cleaned[:6]

        logger.warning("30 天计划解析失败，回退为场景默认建议")
        if scene["key"] == "kaoyan":
            return [
                "第1周：回看本场最低分维度，针对它重答 3 道核心题并录音复盘",
                "第1周：梳理个人陈述里的科研/毕设亮点，补齐可量化成果",
                "第2周：按复试科目过一遍核心概念，把答不上来的点整理成清单",
                "第3周：每天一段英文自我介绍 + 3 个专业问题的英文作答",
                "第4周：完整走一遍三轮模拟复试，对比首周表现看是否抬升",
            ]
        return [
            "第1周：回看本场最低分维度，针对它重答 3 道题并录音复盘",
            "第1周：用 STAR 法则重写核心项目表达，补齐背景、动作与指标",
            "第2周：整理简历里最常被追问的 2 个项目，补齐架构与技术取舍",
            "第3周：完成 2 次限时模拟面试，重点训练追问环节的抗压与应变",
            "第4周：限时作答整套高频真题，对比首周得分验收改进效果",
        ]

    @staticmethod
    def _split_dims(radar: dict[str, float], n: int = 2) -> tuple[list[str], list[str]]:
        if not radar:
            return [], []
        ordered = sorted(radar.items(), key=lambda kv: kv[1], reverse=True)
        highs = [f"{k} {v:.1f} 分" for k, v in ordered[:n]]
        if len(ordered) <= n:
            lows = [f"{k} {v:.1f} 分" for k, v in ordered[-1:]]
        else:
            lows = [f"{k} {v:.1f} 分" for k, v in ordered[-n:]]
        return highs, lows

    @staticmethod
    def _build_markdown(
        *,
        scene: dict,
        labels: dict,
        meta: dict,
        round_summaries: list[dict],
        radar: dict[str, float],
        total: float,
        plan: list[str],
        highs: list[str],
        lows: list[str],
    ) -> str:
        rounds_txt = "、".join(scene_round_label(scene["key"], r) for r in meta["rounds_done"]) or "无"
        lines = [
            f"# {meta['company']} · {scene['label']}复盘报告",
            "",
            f"> 生成时间：{meta['generated_at']}　|　"
            f"难度：{DIFFICULTY_NAMES.get(meta['difficulty'], meta['difficulty'])}"
            f"{'　|　**提前结束**' if meta['is_early_exit'] else ''}",
            "",
            f"## 一、{scene['scene_noun']}概况",
            "",
            f"- **{labels['target']}**：{meta['company']}",
            f"- **{labels['position']}**：{meta['position']}",
            f"- **完成轮次**：{rounds_txt}",
            f"- **作答题数**：{meta['answer_count']} 题",
            f"- **综合得分**：{total:.1f} / 100",
        ]
        if radar:
            lines += ["", "## 二、能力雷达", "", "| 维度 | 得分 |", "| --- | --- |"]
            for k, v in sorted(radar.items(), key=lambda kv: kv[1], reverse=True):
                lines.append(f"| {k} | {v:.1f} |")
            if highs:
                lines += ["", f"**表现最好**：{'、'.join(highs)}"]
            if lows:
                lines += ["", f"**最该补**：{'、'.join(lows)}"]
        lines += ["", "## 三、分轮小结", ""]
        if round_summaries:
            for rs in round_summaries:
                lines.append(f"### {scene_round_label(scene['key'], rs['round'])}")
                lines.append("")
                for d in rs["dimensions"]:
                    lines.append(f"- **{d['dimension']}**：{d['score']:.1f} 分 — {d['comment']}")
                lines.append("")
        else:
            lines += ["本场没有产生评分记录。", ""]
        lines += ["## 四、30 天改进计划", ""]
        for i, p in enumerate(plan, 1):
            lines.append(f"{i}. {p}")
        lines += ["", "---", "", "_由 AI 模拟面试系统生成，评分仅供参考，建议结合真实面试反馈一起看。_"]
        return "\n".join(lines)
