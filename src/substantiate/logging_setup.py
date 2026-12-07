import structlog
from structlog.contextvars import bind_contextvars, merge_contextvars


def configure_logging() -> None:
    """Emit one JSON object per log line, with context-bound ids included."""
    structlog.configure(
        processors=[
            merge_contextvars,
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso", utc=True),
            structlog.processors.JSONRenderer(),
        ],
    )


def bind_log_ids(
    *,
    request_id: str | None = None,
    investigation_id: str | None = None,
) -> None:
    """Bind ids to the current context. Unset ids are not added to the log."""
    ids = {"request_id": request_id, "investigation_id": investigation_id}
    bind_contextvars(**{key: value for key, value in ids.items() if value is not None})
