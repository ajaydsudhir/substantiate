"""API keys and request size limits.

A key is compared in constant time and never echoed back. With no keys configured the
API is open: that is for local development only, and the demo host sets keys.
"""

import contextlib
import hashlib
import hmac
import math
import time
from collections import deque
from collections.abc import Callable, Mapping
from typing import Annotated, Protocol

from fastapi import Header, HTTPException, Request
from fastapi.responses import JSONResponse
from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

API_KEY_HEADER = "X-API-Key"
# Failed key checks per client address per minute. A correct key is never counted,
# so a wrong key only blocks further guesses from the same address.
AUTH_FAILURES_PER_MINUTE = 10


class HitLimiter(Protocol):
    """What the request checks need: None if allowed, else seconds to wait. Satisfied by
    the in-process `RateLimiter` and by the Postgres-backed one (7.3)."""

    def hit(self, bucket: str) -> float | None: ...


def _client_address(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def _bucket(identity: str) -> str:
    return hashlib.sha256(identity.encode()).hexdigest()


def require_api_key(
    request: Request,
    x_api_key: Annotated[str | None, Header()] = None,
) -> None:
    keys: frozenset[str] = request.app.state.api_keys
    if not keys:
        return
    if x_api_key is not None and any(
        hmac.compare_digest(x_api_key.encode(), key.encode()) for key in keys
    ):
        return
    failures: HitLimiter = request.app.state.auth_failures
    retry_after = failures.hit(_bucket(_client_address(request)))
    if retry_after is not None:
        raise HTTPException(
            status_code=429,
            detail="too many failed key checks",
            headers={"Retry-After": str(retry_after)},
        )
    raise HTTPException(
        status_code=401,
        detail="missing or invalid API key",
        headers={"WWW-Authenticate": API_KEY_HEADER},
    )


class RateLimiter:
    """Sliding-window limit per bucket, kept in this process.

    With several worker processes each keeps its own count, so the effective limit
    is per process. The demo runs one process.
    """

    def __init__(
        self,
        *,
        limit: int,
        window_seconds: float = 60.0,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if limit < 1 or window_seconds <= 0:
            raise ValueError("limit must be at least 1 and the window positive")
        self._limit = limit
        self._window = window_seconds
        self._clock = clock
        self._hits: dict[str, deque[float]] = {}

    def hit(self, bucket: str) -> float | None:
        """Record one request. None if allowed, else seconds until the next is."""
        now = self._clock()
        hits = self._hits.setdefault(bucket, deque())
        while hits and now - hits[0] >= self._window:
            hits.popleft()
        if len(hits) >= self._limit:
            return math.ceil((hits[0] + self._window - now) * 1000) / 1000
        hits.append(now)
        return None


def rate_limit(
    request: Request,
    x_api_key: Annotated[str | None, Header()] = None,
) -> None:
    """Dependency: one bucket per API key, or per client address in open mode.

    In open mode the key header is ignored: any caller could change it to get a
    fresh bucket on every request.
    """
    limiter: HitLimiter | None = request.app.state.rate_limiter
    if limiter is None:
        return
    keys: frozenset[str] = request.app.state.api_keys
    identity = x_api_key if keys and x_api_key else _client_address(request)
    retry_after = limiter.hit(_bucket(identity))
    if retry_after is not None:
        raise HTTPException(
            status_code=429,
            detail="rate limit exceeded",
            headers={"Retry-After": str(retry_after)},
        )


class _BodyTooLarge(Exception):
    """Raised inside `receive` when the body grows past the limit."""


class BodySizeLimit:
    """Refuses a body over the limit with 413, whether or not it declares its size.

    A declared Content-Length is checked first. The bytes actually read are counted
    too, so a request that omits the header or lies about it is still stopped.
    """

    def __init__(
        self,
        app: ASGIApp,
        max_bytes: int,
        *,
        per_path: Mapping[str, int] | None = None,
    ) -> None:
        self._app = app
        self._max = max_bytes
        # Routes with their own, larger limit (the upload route), by exact path.
        self._per_path = dict(per_path or {})

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self._app(scope, receive, send)
            return
        limit = self._per_path.get(str(scope.get("path", "")), self._max)
        for name, value in scope.get("headers", []):
            if name == b"content-length":
                try:
                    declared = int(value)
                except ValueError:
                    declared = limit + 1
                if declared > limit:
                    await self._refuse(scope, receive, send)
                    return
                break

        received = 0
        exceeded = False
        started = False

        async def counted_receive() -> Message:
            nonlocal received, exceeded
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > limit:
                    exceeded = True
                    raise _BodyTooLarge
            return message

        async def tracked_send(message: Message) -> None:
            nonlocal started
            # Once the body is over the limit, the app's own error reply (FastAPI
            # turns a failed body read into 400) is dropped in favour of the 413.
            if exceeded and not started:
                return
            if message["type"] == "http.response.start":
                started = True
            await send(message)

        with contextlib.suppress(_BodyTooLarge):
            await self._app(scope, counted_receive, tracked_send)
        if exceeded and not started:
            await self._refuse(scope, receive, send)

    async def _refuse(self, scope: Scope, receive: Receive, send: Send) -> None:
        response = JSONResponse(
            status_code=413, content={"detail": "request body is too large"}
        )
        await response(scope, receive, send)


# Policy for the bundle at /app/ (frontend plan 6.7). Scripts come from this
# origin only: no inline script, no eval. Styles allow inline, for KaTeX.
FRONTEND_CSP = (
    "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
    "img-src 'self' blob:; connect-src 'self'; font-src 'self'; frame-ancestors 'none'"
)


class FrontendHeaders:
    """Adds the frontend headers to /app responses. API routes are unchanged."""

    def __init__(self, app: ASGIApp) -> None:
        self._app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        path = str(scope.get("path", ""))
        if scope["type"] != "http" or not (path == "/app" or path.startswith("/app/")):
            await self._app(scope, receive, send)
            return

        async def send_with_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                headers["Content-Security-Policy"] = FRONTEND_CSP
                headers["X-Content-Type-Options"] = "nosniff"
            await send(message)

        await self._app(scope, receive, send_with_headers)
