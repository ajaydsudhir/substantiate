"""Request dependencies: the clock. Database access goes through the read port
(`api/read_port.py`) for reads, and through explicit sessions in the write routes."""

from datetime import UTC, datetime
from typing import Annotated

from fastapi import Depends, Request


def get_now(request: Request) -> datetime:
    clock = request.app.state.clock
    now: datetime = clock()
    return now


def utc_now() -> datetime:
    return datetime.now(UTC)


Now = Annotated[datetime, Depends(get_now)]
