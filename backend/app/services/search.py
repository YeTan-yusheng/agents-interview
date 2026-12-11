"""联网情报检索服务：支持 Bing / Tavily / SearXNG，带进程内 TTL 缓存与安全降级。"""
from __future__ import annotations

import logging
import time
from typing import Dict, List

import httpx

from app.core.config import settings

logger = logging.getLogger(__name__)

CACHE_TTL = 3600 * 24
_CACHE_MAX_KEYS = 512
_cache: dict[str, tuple[float, List[Dict]]] = {}


def _cache_get(key: str) -> List[Dict] | None:
    hit = _cache.get(key)
    if not hit:
        return None
    exp, val = hit
    if time.monotonic() >= exp:
        _cache.pop(key, None)
        return None
    return val


def _cache_set(key: str, val: List[Dict]) -> None:
    now = time.monotonic()
    if len(_cache) >= _CACHE_MAX_KEYS:
        for k in [k for k, (exp, _) in _cache.items() if exp <= now]:
            _cache.pop(k, None)
        while len(_cache) >= _CACHE_MAX_KEYS:
            oldest = min(_cache, key=lambda k: _cache[k][0])
            _cache.pop(oldest, None)
    _cache[key] = (now + CACHE_TTL, val)


def clear_search_cache() -> None:
    _cache.clear()


async def cached_search(query: str, limit: int = 5) -> List[Dict]:
    key = f"{settings.search_provider}:{limit}:{query}"
    cached = _cache_get(key)
    if cached is not None:
        return cached
    results = await web_search(query, limit)
    _cache_set(key, results)
    return results


async def web_search(query: str, limit: int = 5) -> List[Dict]:
    provider = (settings.search_provider or "bing").strip().lower()
    if provider == "bing" and not settings.bing_api_key and settings.tavily_api_key:
        provider = "tavily"
    try:
        if provider == "bing":
            return await _bing_search(query, limit)
        if provider == "tavily":
            return await _tavily_search(query, limit)
        if provider == "searxng":
            return await _searxng_search(query, limit)
    except Exception as exc:
        logger.warning("搜索失败 provider=%s，已降级为占位结果：%s", provider, exc)
        return _mock_search(query)
    return _mock_search(query)


async def _bing_search(query: str, limit: int) -> List[Dict]:
    if not settings.bing_api_key:
        return _mock_search(query)
    url = "https://api.bing.microsoft.com/v7.0/search"
    headers = {"Ocp-Apim-Subscription-Key": settings.bing_api_key}
    params = {"q": query, "count": limit, "mkt": "zh-CN"}
    async with httpx.AsyncClient(timeout=15) as client:
        resp = await client.get(url, headers=headers, params=params)
        resp.raise_for_status()
        data = resp.json()
    items = data.get("webPages", {}).get("value", [])
    return [{"title": i["name"], "snippet": i["snippet"], "url": i["url"]} for i in items[:limit]]


async def _tavily_search(query: str, limit: int) -> List[Dict]:
    if not settings.tavily_api_key:
        return _mock_search(query)
    url = "https://api.tavily.com/search"
    payload = {"api_key": settings.tavily_api_key, "query": query, "max_results": limit}
    async with httpx.AsyncClient(timeout=15) as client:
        resp = await client.post(url, json=payload)
        resp.raise_for_status()
        data = resp.json()
    return [{"title": r["title"], "snippet": r["content"], "url": r["url"]} for r in data.get("results", [])]


async def _searxng_search(query: str, limit: int) -> List[Dict]:
    url = "https://searx.work/search"
    params = {"q": query, "format": "json"}
    async with httpx.AsyncClient(timeout=15) as client:
        resp = await client.get(url, params=params)
        resp.raise_for_status()
        data = resp.json()
    return [
        {"title": r["title"], "snippet": r.get("content", ""), "url": r["url"]}
        for r in data.get("results", [])[:limit]
    ]


def _mock_search(query: str) -> List[Dict]:
    return [{"title": f"关于 {query} 的搜索结果", "snippet": "未配置搜索 API Key，返回占位结果。", "url": ""}]
