"""Session routes. Closing a session purges its investigations, nothing else."""

from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException, Request, status

from substantiate.api.deps import DbSession, Now
from substantiate.api.schemas import SessionClosedOut, SessionOut
from substantiate.storage.session_repository import SessionBusy, SessionRepository

router = APIRouter(tags=["sessions"])


@router.post("/sessions", status_code=status.HTTP_201_CREATED)
def create_session(db: DbSession, now: Now) -> SessionOut:
    record = SessionRepository(db).open_session(uuid4(), now)
    # Commit before returning: the client may ask about this session at once.
    db.commit()
    return SessionOut.of(record)


@router.delete("/sessions/{session_id}")
def close_session(
    session_id: UUID,
    db: DbSession,
    now: Now,
    request: Request,
) -> SessionClosedOut:
    repo = SessionRepository(db)
    with request.app.state.admission:
        if repo.get_session(session_id) is None:
            raise HTTPException(status_code=404, detail="session not found")
        try:
            purged = repo.close(session_id, now)
        except SessionBusy as error:
            raise HTTPException(
                status_code=409,
                detail="a question is still running; close the session after it ends",
            ) from error
        db.commit()
    return SessionClosedOut(
        id=session_id, status="closed", purged_investigations=purged
    )
