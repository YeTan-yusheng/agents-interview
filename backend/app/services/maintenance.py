"""Checkpoint 生命周期维护：孤儿/过期清理与会话内旧步数裁剪。"""
from __future__ import annotations

import asyncio
import logging
import os
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.interview_graph import get_checkpointer
from app.core.config import settings
from app.core.db import AsyncSessionLocal
from app.models.interview import Interview, STATUS_COMPLETED

logger = logging.getLogger(__name__)

_prune_task: asyncio.Task | None = None
_last_result: dict[str, Any] = {}


async def checkpoint_stats() -> dict[str, int]:
    """统计当前 SQLite checkpointer 中的会话数、步数、writes 行数与文件大小。"""
    saver = get_checkpointer()
    if saver is None:
        return {"threads": 0, "steps": 0, "writes": 0, "db_bytes": 0}

    await saver.setup()
    async with saver.lock, saver.conn.cursor() as cur:
        await cur.execute("SELECT COUNT(DISTINCT thread_id), COUNT(*) FROM checkpoints")
        row = await cur.fetchone()
        threads = int(row[0] or 0) if row else 0
        steps = int(row[1] or 0) if row else 0

        await cur.execute("SELECT COUNT(*) FROM writes")
        wrow = await cur.fetchone()
        writes = int(wrow[0] or 0) if wrow else 0

        db_bytes = 0
        await cur.execute("PRAGMA database_list")
        for _seq, name, file_path in await cur.fetchall():
            if name == "main" and file_path and os.path.exists(file_path):
                db_bytes = int(os.path.getsize(file_path))
                break

    return {
        "threads": threads,
        "steps": steps,
        "writes": writes,
        "db_bytes": db_bytes,
    }


async def _find_cleanup_targets(
    db: AsyncSession,
    thread_ids: list[str],
    ttl_days: int,
) -> set[str]:
    """找出已从 MySQL 删除的孤儿 thread，以及完结且超出 TTL 的过期 thread。"""
    if not thread_ids:
        return set()

    all_ids = {
        str(i)
        for i in (await db.scalars(select(Interview.id))).all()
    }
    stale: set[str] = {tid for tid in thread_ids if tid not in all_ids}

    if ttl_days > 0:
        cutoff = datetime.now() - timedelta(days=ttl_days)
        expired_ids = (
            await db.scalars(
                select(Interview.id).where(
                    Interview.status == STATUS_COMPLETED,
                    Interview.created_at < cutoff,
                )
            )
        ).all()
        for iid in expired_ids:
            if str(iid) in thread_ids:
                stale.add(str(iid))
    return stale


async def _prune_thread_steps(saver, thread_id: str, keep_last: int) -> int:
    """保留最近 keep_last 个 checkpoint，删除更早的 checkpoints 与 writes。"""
    if keep_last <= 0:
        return 0
    async with saver.lock, saver.conn.cursor() as cur:
        await cur.execute(
            "SELECT checkpoint_id FROM checkpoints "
            "WHERE thread_id = ? ORDER BY checkpoint_id DESC",
            (thread_id,),
        )
        rows = await cur.fetchall()
        if len(rows) <= keep_last:
            return 0
        obsolete = [r[0] for r in rows[keep_last:]]
        placeholders = ",".join("?" for _ in obsolete)
        params = [thread_id, *obsolete]
        await cur.execute(
            f"DELETE FROM writes WHERE thread_id = ? AND checkpoint_id IN ({placeholders})",
            params,
        )
        await cur.execute(
            f"DELETE FROM checkpoints WHERE thread_id = ? AND checkpoint_id IN ({placeholders})",
            params,
        )
        await saver.conn.commit()
        return len(obsolete)


async def prune_once(
    db: AsyncSession | None = None,
    ttl_days: int | None = None,
    keep_last: int | None = None,
) -> dict[str, Any]:
    """执行一次完整的 checkpoint 清理（孤儿/过期整链删除 + 会话内 step 裁剪）。"""
    global _last_result
    eff_ttl = settings.checkpoint_ttl_days if ttl_days is None else int(ttl_days)
    eff_keep = settings.checkpoint_keep_last if keep_last is None else int(keep_last)

    saver = get_checkpointer()
    if saver is None:
        result = {
            "enabled": False,
            "policy": {"ttl_days": eff_ttl, "keep_last": eff_keep},
            "stale_threads": 0,
            "trimmed_threads": 0,
            "deleted_steps": 0,
            "remaining": {"threads": 0, "steps": 0, "writes": 0, "db_bytes": 0},
        }
        _last_result = result
        return result

    await saver.setup()
    async with saver.lock, saver.conn.cursor() as cur:
        await cur.execute("SELECT DISTINCT thread_id FROM checkpoints")
        thread_ids = [str(r[0]) for r in await cur.fetchall()]

    if db is not None:
        stale = await _find_cleanup_targets(db, thread_ids, eff_ttl)
    else:
        async with AsyncSessionLocal() as session:
            stale = await _find_cleanup_targets(session, thread_ids, eff_ttl)

    for tid in stale:
        await saver.adelete_thread(tid)

    trimmed_threads = 0
    deleted_steps = 0
    for tid in thread_ids:
        if tid in stale:
            continue
        removed = await _prune_thread_steps(saver, tid, eff_keep)
        if removed > 0:
            trimmed_threads += 1
            deleted_steps += removed

    remaining = await checkpoint_stats()
    result = {
        "enabled": True,
        "policy": {"ttl_days": eff_ttl, "keep_last": eff_keep},
        "stale_threads": len(stale),
        "trimmed_threads": trimmed_threads,
        "deleted_steps": deleted_steps,
        "remaining": remaining,
    }
    _last_result = result
    return result


async def _prune_loop(interval_min: int) -> None:
    while True:
        await asyncio.sleep(interval_min * 60)
        try:
            res = await prune_once()
            logger.info(
                "checkpoint prune: 清理会话 %s 个，裁剪会话 %s 个（%s 步），剩余 %s 步",
                res["stale_threads"],
                res["trimmed_threads"],
                res["deleted_steps"],
                res["remaining"].get("steps", 0),
            )
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.warning("checkpoint 自动清理异常：%s", exc)


async def start_prune_scheduler() -> asyncio.Task | None:
    """应用启动时按配置拉起后台清理任务。"""
    global _prune_task
    interval = int(settings.checkpoint_prune_interval_min)
    if interval <= 0:
        logger.info("checkpoint 自动清理已关闭（checkpoint_prune_interval_min=0）")
        return None
    _prune_task = asyncio.create_task(_prune_loop(interval))
    logger.info("checkpoint 自动清理已启动，周期 %s 分钟", interval)
    return _prune_task


async def stop_prune_scheduler() -> None:
    """应用退出时优雅取消后台清理任务。"""
    global _prune_task
    if _prune_task and not _prune_task.done():
        _prune_task.cancel()
        try:
            await _prune_task
        except asyncio.CancelledError:
            pass
    _prune_task = None


def last_prune_result() -> dict[str, Any]:
    return _last_result
