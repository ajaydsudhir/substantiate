"""Session routes. Closing a session purges its investigations, nothing else.

In replay mode (step 266) there is one fixed session. Opening it stores nothing, and
closing it changes nothing: it purges no investigation, because there are none to purge.
"""

from pathlib import Path
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException, Request, status
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from substantiate.api.deps import Now
from substantiate.api.replay import REPLAY_SESSION_ID
from substantiate.api.schemas import SessionClosedOut, SessionOut
from substantiate.api.uploads import release_session_uploads
from substantiate.storage.session_repository import SessionBusy, SessionRepository

router = APIRouter(tags=["sessions"])


def _engine_of(request: Request) -> Engine:
    engine: Engine | None = request.app.state.engine
    if engine is None:
        raise HTTPException(status_code=503, detail="database is not configured")
    return engine


@router.post("/sessions", status_code=status.HTTP_201_CREATED)
def create_session(request: Request, now: Now) -> SessionOut:
    replay = request.app.state.replay
    if replay is not None:
        return SessionOut.of(replay.open_session(now))
    with Session(_engine_of(request)) as db:
        record = SessionRepository(db).open_session(uuid4(), now)
        # Commit before returning: the client may ask about this session at once.
        db.commit()
    return SessionOut.of(record)


@router.get("/sessions/{session_id}")
def read_session(session_id: UUID, now: Now, request: Request) -> SessionOut:
    """The session as it stands, for a client that reloads. A closed or expired session
    still reads back, as closed. Reading an open session counts as activity."""
    replay = request.app.state.replay
    if replay is not None:
        if session_id != REPLAY_SESSION_ID:
            raise HTTPException(status_code=404, detail="session not found")
        return SessionOut.of(replay.open_session(now))
    with Session(_engine_of(request)) as db:
        repo = SessionRepository(db)
        record = repo.get_session(session_id, for_update=True)
        if record is None:
            raise HTTPException(status_code=404, detail="session not found")
        if record.is_open:
            # Same lock as expiry: a reload cannot race a close that is already running.
            repo.touch(session_id, now)
            db.commit()
            record = repo.get_session(session_id)
            assert record is not None
    return SessionOut.of(record)


@router.delete("/sessions/{session_id}")
def close_session(
    session_id: UUID,
    now: Now,
    request: Request,
) -> SessionClosedOut:
    if request.app.state.replay is not None:
        if session_id != REPLAY_SESSION_ID:
            raise HTTPException(status_code=404, detail="session not found")
        return SessionClosedOut(id=session_id, status="closed", purged_investigations=0)
    with request.app.state.admission, Session(_engine_of(request)) as db:
        repo = SessionRepository(db)
        if repo.get_session(session_id) is None:
            raise HTTPException(status_code=404, detail="session not found")
        sources = repo.session_source_ids(session_id)
        try:
            purged = repo.close(session_id, now)
        except SessionBusy as error:
            raise HTTPException(
                status_code=409,
                detail="a question is still running; close the session after it ends",
            ) from error
        db.commit()
    upload_root = request.app.state.upload_dir
    if upload_root is not None:
        # After the commit: a blob is deleted only once no session refers to it.
        release_session_uploads(_engine_of(request), Path(upload_root), session_id)
    page_store = request.app.state.page_store
    if page_store is not None:
        for source_id in sources:
            page_store.remove_source(source_id)
    return SessionClosedOut(
        id=session_id, status="closed", purged_investigations=purged
    )
