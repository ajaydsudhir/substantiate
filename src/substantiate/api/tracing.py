"""Request ids: accept or create X-Request-ID, bind it to the request's log lines.

The investigation task is created inside the ask request, so its log lines carry the
request_id too. The service binds investigation_id, so one investigation can be
followed from the request that started it to the workers.
"""

import re
import uuid

import structlog
from starlette.types import ASGIApp, Message, Receive, Scope, Send
from structlog.contextvars import bound_contextvars

HEADER = "X-Request-ID"
_HEADER_KEY = b"x-request-id"
# Only short plain tokens are echoed back, so a client cannot inject log lines.
_SAFE_ID = re.compile(r"[A-Za-z0-9_-]{1,64}")

log = structlog.get_logger()


class RequestIdMiddleware:
    """Pure ASGI middleware, so the bound ids reach the route's own task."""

    def __init__(self, app: ASGIApp) -> None:
        self._app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self._app(scope, receive, send)
            return

        incoming = dict(scope.get("headers", [])).get(_HEADER_KEY, b"")
        candidate = incoming.decode("latin-1")
        request_id = candidate if _SAFE_ID.fullmatch(candidate) else uuid.uuid4().hex
        status = 0

        async def send_with_id(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
                headers = [
                    *message.get("headers", []),
                    (_HEADER_KEY, request_id.encode()),
                ]
                message = {**message, "headers": headers}
            await send(message)

        with bound_contextvars(request_id=request_id):
            await self._app(scope, receive, send_with_id)
            log.info(
                "request handled",
                method=scope["method"],
                path=scope["path"],
                status=status,
            )
