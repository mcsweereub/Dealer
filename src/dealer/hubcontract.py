"""The backend contract every hub app follows (to be moved into a shared hub-kit package).

A backend:
- listens on 127.0.0.1:<port> only (the port is given by whoever starts it);
- answers GET /health with {"status": "ok", "app": <id>, "version": <v>} and no token;
- requires the session token (env HUB_TOKEN) on every other request, sent as the
  X-Hub-Token header, or as ?token= where headers can't be set (EventSource streams);
- rejects requests whose Host isn't loopback (blocks DNS-rebinding from web pages);
- exits when its process is terminated.

Any language can implement it; this module is the Python helper.
"""

from __future__ import annotations

import hmac
import json
import os
import socket
from collections.abc import Awaitable, Callable, MutableMapping
from typing import Any
from urllib.parse import parse_qs

TOKEN_ENV = "HUB_TOKEN"
TOKEN_HEADER = b"x-hub-token"
LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "[::1]"}
OPEN_PATHS = {"/health"}

Scope = MutableMapping[str, Any]
ASGIApp = Callable[[Scope, Callable, Callable], Awaitable[None]]


def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class HubGuard:
    """ASGI middleware: loopback Host check + session token check.

    With no token configured (plain `dealer-api` during development) only the Host
    check applies. Static UI files are open too: the page itself holds no data, and it
    needs to load before it can send the token.
    """

    def __init__(self, app: ASGIApp, token: str | None = None, *,
                 open_paths: frozenset[str] = frozenset(), open_prefixes: tuple[str, ...] = ()):
        self.app = app
        self.token = token if token is not None else os.environ.get(TOKEN_ENV) or None
        self.open_paths = OPEN_PATHS | open_paths
        self.open_prefixes = open_prefixes

    async def __call__(self, scope: Scope, receive: Callable, send: Callable) -> None:
        if scope["type"] == "websocket":  # not used by this contract: refuse rather than guard
            await send({"type": "websocket.close", "code": 1008})
            return
        if scope["type"] != "http":  # lifespan
            await self.app(scope, receive, send)
            return
        headers = dict(scope.get("headers") or [])
        host = headers.get(b"host", b"").decode("latin-1").rsplit(":", 1)[0]
        if host not in LOOPBACK_HOSTS:
            await _deny(send, 421, "host_not_allowed")
            return
        path = scope.get("path", "")
        if self.token and not self._is_open(path):
            given = headers.get(TOKEN_HEADER, b"").decode("latin-1")
            if not given:
                given = (parse_qs(scope.get("query_string", b"").decode("latin-1")).get("token") or [""])[0]
            if not hmac.compare_digest(given, self.token):
                await _deny(send, 401, "bad_token")
                return
        await self.app(scope, receive, send)

    def _is_open(self, path: str) -> bool:
        return path in self.open_paths or any(path.startswith(p) for p in self.open_prefixes)


async def _deny(send: Callable, status: int, code: str) -> None:
    body = json.dumps({"ok": False, "error": {"code": code}}).encode()
    await send({"type": "http.response.start", "status": status,
                "headers": [(b"content-type", b"application/json"),
                            (b"content-length", str(len(body)).encode())]})
    await send({"type": "http.response.body", "body": body})
