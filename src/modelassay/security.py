"""Request checks that keep this local app private to the person running it."""

from __future__ import annotations

import json
from collections.abc import Awaitable, Callable, MutableMapping
from typing import Any
from urllib.parse import urlsplit

Message = MutableMapping[str, Any]
Receive = Callable[[], Awaitable[Message]]
Send = Callable[[Message], Awaitable[None]]
App = Callable[[Message, Receive, Send], Awaitable[None]]

MAX_BODY = 8 * 1024 * 1024
LOCAL_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
HEADERS = {
    "content-security-policy": (
        "default-src 'none'; script-src 'self'; style-src 'self'; font-src 'self'; img-src 'self' data:; "
        "connect-src 'self'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'"
    ),
    "x-content-type-options": "nosniff",
    "x-frame-options": "DENY",
    "referrer-policy": "no-referrer",
    "cross-origin-opener-policy": "same-origin",
    "cross-origin-resource-policy": "same-origin",
    "permissions-policy": "camera=(), microphone=(), geolocation=()",
}


class LocalGuard:
    """Refuse other hosts, other websites and oversized bodies before any handler runs."""

    def __init__(self, app: App, extra_hosts: list[str]) -> None:
        self._app = app
        self._hosts = LOCAL_HOSTS | set(extra_hosts)

    def _problem(self, scope: Message, headers: dict[str, str]) -> tuple[int, str, str] | None:
        host = headers.get("host", "")
        if urlsplit(f"//{host}").hostname not in self._hosts:
            return 403, "host_refused", "This address is not allowed to reach ModelAssay"
        if scope["method"] in {"GET", "HEAD"}:
            return None
        origin = headers.get("origin")
        if origin is not None and urlsplit(origin).netloc != host:
            return 403, "origin_refused", "Requests from other websites are refused"
        if headers.get("sec-fetch-site", "same-origin") not in {"same-origin", "none"}:
            return 403, "origin_refused", "Requests from other websites are refused"
        if "transfer-encoding" in headers:
            return 411, "length_required", "The request must state its size"
        length = headers.get("content-length", "0")
        if not length.isdecimal() or int(length) > MAX_BODY:
            return 413, "too_large", "That file is too large. The limit is 8 MB."
        kind = headers.get("content-type", "").split(";")[0].strip().lower()
        if int(length) and kind != "application/json":
            return 415, "json_only", "Send JSON"
        return None

    async def __call__(self, scope: Message, receive: Receive, send: Send) -> None:
        if scope["type"] == "websocket":
            await send({"type": "websocket.close", "code": 1008})
            return
        if scope["type"] != "http":
            await self._app(scope, receive, send)
            return

        async def send_with_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                extra = dict(HEADERS)
                if scope["path"].startswith("/api/"):
                    extra["cache-control"] = "no-store"
                message["headers"] = [
                    *message.get("headers", []),
                    *((k.encode(), v.encode()) for k, v in extra.items()),
                ]
            await send(message)

        headers = {key.decode("latin-1").lower(): value.decode("latin-1") for key, value in scope["headers"]}
        try:
            problem = self._problem(scope, headers)
        except ValueError:
            problem = (400, "bad_request", "The request address could not be read")
        if problem is None:
            await self._app(scope, receive, send_with_headers)
            return
        status, code, text = problem
        body = json.dumps({"error": {"code": code, "message": text}}).encode()
        start = {
            "type": "http.response.start",
            "status": status,
            "headers": [(b"content-type", b"application/json")],
        }
        await send_with_headers(start)
        await send({"type": "http.response.body", "body": body})
