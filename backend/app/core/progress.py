"""会前链的进度信号：named_run 包裹协程工厂并发出带名字的 LangChain 事件。"""
from __future__ import annotations

from typing import Callable, Optional

from langchain_core.runnables import RunnableLambda

STAGE_PREFIX = "prep:"

_FIXED_LABELS = {
    "prep:resume_digger": "正在深挖个人材料与项目细节",
    "prep:jd_profiler": "正在分析目标画像与考察方向",
    "prep:intel_researcher": "正在检索目标单位公开情报",
}


async def named_run(name: str, coro_factory: Callable[[], object]):
    """把一次异步调用包成具名 Runnable，使 astream_events(v2) 可按名字下发进度事件。"""

    async def _run(_):
        return await coro_factory()

    return await RunnableLambda(_run).with_config(run_name=name).ainvoke(None)


def stage_label(name: str, scene_key: Optional[str] = None) -> Optional[str]:
    if not name or not name.startswith(STAGE_PREFIX):
        return None
    if name in _FIXED_LABELS:
        return _FIXED_LABELS[name]
    if name.startswith(f"{STAGE_PREFIX}qbank:"):
        from app.core.scenes import scene_round_label

        code = name.rsplit(":", 1)[-1]
        return f"正在生成「{scene_round_label(scene_key or 'job', code)}」的题目"
    return None
