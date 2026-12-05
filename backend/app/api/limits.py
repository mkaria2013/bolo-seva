"""Rate limits inside the application.

nginx limits requests in the Docker setup, but the application also runs
without nginx (serverless, a bare uvicorn). The endpoints that cost money or
time are limited here as well: speech goes to a paid provider, a document
goes to OCR, an upload is parsed.

The limit is per caller address, in memory, with a clock a test can replace.
It is a brake on abuse, not an account system: a helper desk serving one
customer stays far below every limit.
"""

from __future__ import annotations

import threading
import time
from collections import deque
from collections.abc import Callable

from fastapi import HTTPException, Request, WebSocket

from app.config import Settings


class RateGuard:
    """At most ``per_minute`` calls from one address in any 60 seconds."""

    def __init__(self, per_minute: int, clock: Callable[[], float] = time.monotonic) -> None:
        self.per_minute = per_minute
        self._clock = clock
        self._lock = threading.Lock()
        self._hits: dict[str, deque[float]] = {}

    def allow(self, key: str) -> bool:
        now = self._clock()
        with self._lock:
            hits = self._hits.setdefault(key, deque())
            while hits and now - hits[0] >= 60.0:
                hits.popleft()
            if len(hits) >= self.per_minute:
                return False
            hits.append(now)
            if len(self._hits) > 5000:  # Forget idle addresses; never grow without end.
                for stale in [k for k, v in self._hits.items() if not v or now - v[-1] >= 60.0]:
                    del self._hits[stale]
            return True


def client_key(request: Request) -> str:
    """The caller's address: the first hop nginx recorded, else the socket peer."""
    forwarded = request.headers.get("x-forwarded-for", "")
    first = forwarded.split(",")[0].strip()
    return first or (request.client.host if request.client else "unknown")


def limit(name: str, per_minute: int) -> Callable[[Request], None]:
    """A FastAPI dependency: refuse with 429 past ``per_minute`` calls a minute per address.

    The guards live on ``app.state.limits`` by name, so a test can put a
    stricter or a looser one in place before it calls the endpoint.
    """

    def check(request: Request) -> None:
        state = request.app.state
        guards: dict[str, RateGuard] | None = getattr(state, "limits", None)
        if guards is None:
            guards = state.limits = {}
        guard = guards.setdefault(name, RateGuard(per_minute))
        if not guard.allow(client_key(request)):
            raise HTTPException(status_code=429, detail="Too many requests. Wait a minute and try again.")

    return check


# --- WebSocket origin -----------------------------------------------------------

_LOCAL_HOSTS = {"localhost", "127.0.0.1", "[::1]", "::1"}


def _host_of(url: str) -> str:
    """"https://example.org:8080/x" -> "example.org"."""
    rest = url.split("://", 1)[-1].split("/", 1)[0]
    if rest.startswith("["):  # An IPv6 literal keeps its brackets.
        return rest.split("]", 1)[0] + "]"
    return rest.rsplit(":", 1)[0] if ":" in rest else rest


def origin_allowed(origin: str | None, settings: Settings, extra: str = "") -> bool:
    """May a page from ``origin`` open the voice socket?

    A browser sends the page's origin with a WebSocket and, unlike for a
    fetch, enforces nothing itself: any website could otherwise open a
    conversation through a visitor's browser. No origin at all is a
    non-browser client (a test, a script) and is allowed.
    """
    if not origin:
        return True
    host = _host_of(origin).lower()
    allowed = set(_LOCAL_HOSTS)
    allowed.add(_host_of(settings.public_base_url).lower())
    allowed.update(_host_of(o.strip()).lower() for o in extra.split(",") if o.strip())
    return host in allowed


async def refuse_foreign_origin(ws: WebSocket, extra: str = "") -> bool:
    """Close the socket when its origin is not ours. True when it was refused."""
    if origin_allowed(ws.headers.get("origin"), ws.app.state.settings, extra):
        return False
    await ws.close(code=1008)
    return True
