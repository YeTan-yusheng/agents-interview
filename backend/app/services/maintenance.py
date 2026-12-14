"""Checkpoint 生命周期维护：孤儿/过期清理与会话内旧步数裁剪。"""
from __future__ import annotations

import asyncio
import logging
import os
from typing import Any

from sqlalchemy import and_, delete, func, or_, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.interview_graph import get_checkpointer
from app.core.config import settings
from app.core.db import AsyncSessionLocal
from app.models.interview import Interview, STATUS_COMPLETED
from app.models.user import EmailCode
from app.services.interview_service import active_interview_stream_ids

logger = logging.getLogger(__name__)

_prune_task: asyncio.Task | None = None
_prune_lock = asyncio.Lock()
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
        writes = int(wrow[0] or 0) if row else 0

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
    """按 SQLite 现有 thread_id 分批查询 MySQL，一次判出孤儿与过期已完成会话。"""
    if not thread_ids:
        return set()

    stale: set[str] = set()
    numeric_ids: list[int] = []
    for tid in thread_ids:
        if tid.isdigit():
            numeric_ids.append(int(tid))
        else:
            stale.add(tid)

    existing_ids: set[int] = set()
    expired_expr = (
        Interview.created_at < func.timestampadd(text("DAY"), -ttl_days, func.now())
        if ttl_days > 0
        else text("0")
    )

    for i in range(0, len(numeric_ids), 500):
        chunk = numeric_ids[i : i + 500]
        rows = (
            await db.execute(
                select(Interview.id, Interview.status, expired_expr).where(Interview.id.in_(chunk))
            )
        ).all()
        for iid, status, is_expired in rows:
            existing_ids.add(int(iid))
            if ttl_days > 0 and status == STATUS_COMPLETED and bool(is_expired):
                stale.add(str(iid))

    for iid in numeric_ids:
        if iid not in existing_ids:
            stale.add(str(iid))
    return stale


async def _prune_thread_steps(saver, thread_id: str, keep_last: int) -> int:
    """保留最近 keep_last 个 checkpoint，直接用 SQLite 子查询删除更早的记录。"""
    if keep_last <= 0:
        return 0
    async with saver.lock, saver.conn.cursor() as cur:
        await cur.execute(
            "DELETE FROM writes WHERE thread_id = ? AND checkpoint_id NOT IN ("
            "SELECT checkpoint_id FROM checkpoints WHERE thread_id = ? ORDER BY checkpoint_id DESC LIMIT ?)",
            (thread_id, thread_id, keep_last),
        )
        await cur.execute(
            "DELETE FROM checkpoints WHERE thread_id = ? AND checkpoint_id NOT IN ("
            "SELECT checkpoint_id FROM checkpoints WHERE thread_id = ? ORDER BY checkpoint_id DESC LIMIT ?)",
            (thread_id, thread_id, keep_last),
        )
        deleted = max(0, int(cur.rowcount or 0))
        await saver.conn.commit()
        return deleted


async def prune_email_codes(db: AsyncSession) -> int:
    """清理已过期或已核销且超出重发冷却期的邮箱验证码记录。"""
    cooldown = max(int(settings.email_code_resend_seconds), 60)
    res = await db.execute(
        delete(EmailCode).where(
            or_(
                EmailCode.expires_at < func.now(),
                and_(
                    EmailCode.used_at.is_not(None),
                    EmailCode.created_at < func.timestampadd(text("SECOND"), -cooldown, func.now()),
                ),
            )
        )
    )
    await db.commit()
    return max(0, int(res.rowcount or 0))


async def prune_once(
    db: AsyncSession | None = None,
    ttl_days: int | None = None,
    keep_last: int | None = None,
) -> dict[str, Any]:
    """执行一次完整的 checkpoint 清理（串行互斥，跳过活跃会话）。"""
    global _last_result
    eff_ttl = settings.checkpoint_ttl_days if ttl_days is None else int(ttl_days)
    eff_keep = settings.checkpoint_keep_last if keep_last is None else int(keep_last)

    async with _prune_lock:
        saver = get_checkpointer()
        if saver is None:
            result = {
                "enabled": False,
                "policy": {"ttl_days": eff_ttl, "keep_last": eff_keep},
                "stale_threads": 0,
                "trimmed_threads": 0,
                "deleted_steps": 0,
                "deleted_email_codes": 0,
                "remaining": {"threads": 0, "steps": 0, "writes": 0, "db_bytes": 0},
            }
            _last_result = result
            return result

        await saver.setup()
        async with saver.lock, saver.conn.cursor() as cur:
            await cur.execute("SELECT DISTINCT thread_id FROM checkpoints")
            thread_ids = [str(r[0]) for r in await cur.fetchall()]

        active_ids = active_interview_stream_ids()
        candidates = [tid for tid in thread_ids if tid not in active_ids]

        if db is not None:
            stale = await _find_cleanup_targets(db, candidates, eff_ttl)
            deleted_email_codes = await prune_email_codes(db)
        else:
            async with AsyncSessionLocal() as session:
                stale = await _find_cleanup_targets(session, candidates, eff_ttl)
                deleted_email_codes = await prune_email_codes(session)

        for tid in stale:
            await saver.adelete_thread(tid)

        trimmed_threads = 0
        deleted_steps = 0
        for tid in candidates:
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
            "deleted_email_codes": deleted_email_codes,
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
                "checkpoint prune: 清理会话 %s 个，裁剪会话 %s 个（%s 步），清理验证码 %s 条，剩余 %s 步",
                res["stale_threads"],
                res["trimmed_threads"],
                res["deleted_steps"],
                res["deleted_email_codes"],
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
