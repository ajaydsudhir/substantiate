"""Ask, read and follow investigations. Runs continue after the ask request ends."""

import asyncio
from collections.abc import AsyncGenerator
from decimal import Decimal
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Request, status
from fastapi.sse import EventSourceResponse, ServerSentEvent
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from substantiate.api.deps import DbSession, Now
from substantiate.api.schemas import (
    AnswerClaimOut,
    AnswerSentenceOut,
    AskIn,
    AskOut,
    InvestigationDetailOut,
    InvestigationOut,
)
from substantiate.api.service import (
    DailyCapReached,
    InvestigationService,
    SessionClosed,
    SessionNotFound,
)
from substantiate.domain.investigation import InvestigationRecord
from substantiate.storage.session_repository import SessionRepository
from substantiate.storage.views import EvidenceView, evidence_view
from substantiate.verification.citation import SUPPORTING

router = APIRouter(tags=["investigations"])

SESSION_HEADER = "X-Session-ID"
POLL_SECONDS = 0.5
MAX_STREAM_SECONDS = 900.0


def get_service(request: Request) -> InvestigationService:
    service: InvestigationService | None = getattr(
        request.app.state, "investigations", None
    )
    if service is None:
        raise HTTPException(status_code=503, detail="investigations are not configured")
    return service


Service = Annotated[InvestigationService, Depends(get_service)]


@router.post("/sessions/{session_id}/ask", status_code=status.HTTP_202_ACCEPTED)
async def ask(
    session_id: UUID, body: AskIn, now: Now, service: Service, request: Request
) -> AskOut:
    if request.app.state.kill_switch:
        # Checked first: while the switch is on, no question starts a run.
        raise HTTPException(status_code=503, detail="investigations are paused")
    try:
        investigation_id = await asyncio.to_thread(
            service.accept, session_id, body.query, now
        )
    except SessionNotFound as error:
        raise HTTPException(status_code=404, detail="session not found") from error
    except SessionClosed as error:
        raise HTTPException(status_code=409, detail="session is closed") from error
    except DailyCapReached as error:
        raise HTTPException(
            status_code=429, detail="daily spending cap reached; try again tomorrow"
        ) from error
    service.launch(investigation_id, session_id, body.query, body.source)
    return AskOut(
        investigation_id=investigation_id, session_id=session_id, status="running"
    )


def _read(engine: Engine, investigation_id: UUID) -> InvestigationRecord | None:
    with Session(engine) as db:
        return SessionRepository(db).get_record(investigation_id)


def _engine_of(request: Request) -> Engine:
    engine: Engine | None = request.app.state.engine
    if engine is None:
        raise HTTPException(status_code=503, detail="database is not configured")
    return engine


def require_investigation(
    investigation_id: UUID,
    request: Request,
    session_id: Annotated[UUID, Header(alias=SESSION_HEADER)],
) -> InvestigationRecord:
    """Dependency: 404 before any response starts, including for the event stream.

    The caller must name the session the investigation belongs to. Any other session
    gets the same 404 as a missing investigation, so ids cannot be probed.
    """
    record = _read(_engine_of(request), investigation_id)
    if record is None or record.investigation.session_id != session_id:
        raise HTTPException(status_code=404, detail="investigation not found")
    return record


Found = Annotated[InvestigationRecord, Depends(require_investigation)]


@router.get("/investigations/{investigation_id}")
def get_investigation(
    record: Found, request: Request, db: DbSession
) -> InvestigationDetailOut:
    cap: Decimal | None = request.app.state.cost_cap_usd
    base = InvestigationOut.of(record, cost_cap_usd=cap)
    claims = _answer_claims(db, record)
    by_id = {claim.id: claim for claim in claims}
    sentences = [
        AnswerSentenceOut(claim_id=claim_id, text=by_id[claim_id].text)
        for claim_id in record.answer_claim_ids
    ]
    return InvestigationDetailOut(
        **base.model_dump(), claims=claims, sentences=sentences
    )


def _answer_claims(db: Session, record: InvestigationRecord) -> list[AnswerClaimOut]:
    """Each claim with its supporting passages. Evidence is read once per passage."""
    pairs = SessionRepository(db).list_claims(record.investigation.id)
    views: dict[UUID, EvidenceView] = {}
    for _, verdicts in pairs:
        for verdict in verdicts:
            if verdict.verification_status not in SUPPORTING:
                continue
            if verdict.evidence_id in views:
                continue
            view = evidence_view(db, verdict.evidence_id)
            if view is not None:
                views[verdict.evidence_id] = view
    return [AnswerClaimOut.of(claim, verdicts, views) for claim, verdicts in pairs]


def _progress(record: InvestigationRecord) -> dict[str, object]:
    return {
        "status": record.investigation.status.value,
        "stage": record.stage,
        "steps": record.steps,
    }


@router.get(
    "/investigations/{investigation_id}/events", response_class=EventSourceResponse
)
async def follow(record: Found, request: Request) -> AsyncGenerator[ServerSentEvent]:
    """Server-sent progress: one event per change, then `done` at the end."""
    investigation_id = record.investigation.id
    engine = _engine_of(request)
    loop = asyncio.get_running_loop()
    deadline = loop.time() + MAX_STREAM_SECONDS
    last: dict[str, object] | None = None
    while True:
        current = _progress(record)
        if current != last:
            yield ServerSentEvent(data=current, event="progress", id=str(record.steps))
            last = current
        if record.investigation.status.value != "running":
            yield ServerSentEvent(data=current, event="done")
            return
        if loop.time() > deadline:
            yield ServerSentEvent(data=current, event="timeout")
            return
        await asyncio.sleep(POLL_SECONDS)
        fresh = await asyncio.to_thread(_read, engine, investigation_id)
        if fresh is None:
            return
        record = fresh
