"""ASGI 层请求体大小闸门：在 Starlette multipart 解析之前拦截超限请求，且不缓冲 SSE 响应。"""
from __future__ import annotations

import logging

logger = logging.getLogger(__name__)

_REJECT_BODY = '{"detail":"请求体过大，已拒绝"}'.encode("utf-8")


class BodySizeLimitMiddleware:
    """纯 ASGI 中间件：不缓冲响应，因此不会破坏 SSE 流式输出。"""

    def __init__(self, app, max_bytes: int = 12 * 1024 * 1024) -> None:
        self.app = app
        self.max_bytes = max(1, int(max_bytes))

    async def __call__(self, scope, receive, send) -> None:
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return

        headers = {k.lower(): v for k, v in (scope.get("headers") or [])}
        raw_len = headers.get(b"content-length")
        if raw_len:
            try:
                if int(raw_len) > self.max_bytes:
                    logger.warning(
                        "请求体 Content-Length=%s 超过上限 %s，已拒绝 method=%s path=%s",
                        raw_len.decode(errors="ignore"),
                        self.max_bytes,
                        scope.get("method"),
                        scope.get("path"),
                    )
                    await self._send_reject(send)
                    return
            except ValueError:
                pass

        received = 0
        drained = 0
        too_large = False
        started = False

        async def limited_receive():
            nonlocal received, drained, too_large
            message = await receive()
            if message.get("type") != "http.request":
                return message
            body = message.get("body") or b""
            more = bool(message.get("more_body"))
            if too_large:
                drained += len(body)
                if drained > self.max_bytes:
                    return {"type": "http.disconnect"}
                return {"type": "http.request", "body": b"", "more_body": more}
            received += len(body)
            if received > self.max_bytes:
                too_large = True
                return {"type": "http.request", "body": b"", "more_body": more}
            return message

        async def guarded_send(message):
            nonlocal started
            if not too_large:
                await send(message)
                return
            if message["type"] == "http.response.start":
                started = True
                await self._send_reject(send)
                return
            if message["type"] == "http.response.body" and started:
                return
            await send(message)

        await self.app(scope, limited_receive, guarded_send)
        if too_large and not started:
            await self._send_reject(send)

    async def _send_reject(self, send) -> None:
        await send(
            {
                "type": "http.response.start",
                "status": 413,
                "headers": [
                    (b"content-type", b"application/json; charset=utf-8"),
                    (b"content-length", str(len(_REJECT_BODY)).encode()),
                    (b"connection", b"close"),
                ],
            }
        )
        await send({"type": "http.response.body", "body": _REJECT_BODY})
