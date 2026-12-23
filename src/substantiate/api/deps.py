"""Request dependencies: one database session per request, and the clock."""

from collections.abc import Iterator
from datetime import UTC, datetime
from typing import Annotated

from fastapi import Depends, HTTPException, Request
from sqlalchemy.orm import Session


def get_db(request: Request) -> Iterator[Session]:
    """Commit as a safety net after the handler. Write routes commit before returning,
    because this commit runs after the response has been sent."""
    engine = request.app.state.engine
    if engine is None:
        raise HTTPException(status_code=503, detail="database is not configured")
    with Session(engine) as db:
        yield db
        db.commit()


def get_now(request: Request) -> datetime:
    clock = request.app.state.clock
    now: datetime = clock()
    return now


def utc_now() -> datetime:
    return datetime.now(UTC)


DbSession = Annotated[Session, Depends(get_db)]
Now = Annotated[datetime, Depends(get_now)]
