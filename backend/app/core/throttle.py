"""进程内滑动窗口限流 / 失败计数：零依赖，作为付费接口与认证接口的第一道闸门。"""
from __future__ import annotations

import time
from fastapi import HTTPException

MAX_KEYS = 4096
KEY_TTL_SEC = 3600.0

_buckets: dict[str, list[float]] = {}


def _sweep(now: float) -> None:
    for key in [k for k, b in _buckets.items() if not b or now - b[-1] > KEY_TTL_SEC]:
        _buckets.pop(key, None)


def _window(key: str, now: float, window_sec: float) -> list[float]:
    return [t for t in _buckets.get(key, ()) if now - t < window_sec]


def hit(
    key: str,
    limit: int,
    window_sec: float = 60.0,
    message: str = "操作太频繁，请稍后再试",
) -> None:
    """记一次操作；窗口内超过 limit 次抛 429。"""
    now = time.monotonic()
    if len(_buckets) > MAX_KEYS:
        _sweep(now)
    bucket = _window(key, now, window_sec)
    if len(bucket) >= max(1, int(limit)):
        _buckets[key] = bucket
        raise HTTPException(status_code=429, detail=message)
    bucket.append(now)
    _buckets[key] = bucket


def record(key: str) -> None:
    """只记一次不做判定，用于登录失败统计。"""
    now = time.monotonic()
    if len(_buckets) > MAX_KEYS:
        _sweep(now)
    bucket = _window(key, now, KEY_TTL_SEC)
    bucket.append(now)
    _buckets[key] = bucket


def blocked_for(key: str, limit: int, window_sec: float) -> int:
    """还需等待的秒数；未达阈值返回 0。"""
    now = time.monotonic()
    bucket = _window(key, now, window_sec)
    if len(bucket) < max(1, int(limit)):
        return 0
    return int(window_sec - (now - bucket[0])) + 1


def clear(key: str) -> None:
    _buckets.pop(key, None)


def reset_all() -> None:
    """测试清理用：清空全部计数。"""
    _buckets.clear()
