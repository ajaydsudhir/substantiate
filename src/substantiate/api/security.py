"""API keys and request size limits.

A key is compared in constant time and never echoed back. With no keys configured the
API is open: that is for local development only, and the demo host sets keys.
"""

import hashlib
import hmac
import math
import time
from collections import deque
from collections.abc import Callable
from typing import Annotated

from fastapi import Header, HTTPException, Request
from fastapi.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

API_KEY_HEADER = "X-API-Key"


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
    """Dependency: one bucket per API key, or per client address in open mode."""
    limiter: RateLimiter | None = request.app.state.rate_limiter
    if limiter is None:
        return
    identity = x_api_key or (request.client.host if request.client else "unknown")
    bucket = hashlib.sha256(identity.encode()).hexdigest()
    retry_after = limiter.hit(bucket)
    if retry_after is not None:
        raise HTTPException(
            status_code=429,
            detail="rate limit exceeded",
            headers={"Retry-After": str(retry_after)},
        )


class BodySizeLimit:
    """Refuses a request whose declared Content-Length is over the limit (413).

    A body sent without Content-Length is not measured here. The routes that take
    a body also cap their own fields, so the exposure is bounded.
    """

    def __init__(self, app: ASGIApp, max_bytes: int) -> None:
        self._app = app
        self._max = max_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http":
            for name, value in scope.get("headers", []):
                if name == b"content-length":
                    try:
                        declared = int(value)
                    except ValueError:
                        declared = self._max + 1
                    if declared > self._max:
                        response = JSONResponse(
                            status_code=413,
                            content={"detail": "request body is too large"},
                        )
                        await response(scope, receive, send)
                        return
                    break
        await self._app(scope, receive, send)
