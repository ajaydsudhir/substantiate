"""Ask, read and follow investigations. Runs continue after the ask request ends."""

import asyncio
from collections.abc import AsyncGenerator
from decimal import Decimal
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Request, status
from fastapi.sse import EventSourceResponse, ServerSentEvent

from substantiate.api.deps import Now
from substantiate.api.read_port import ReadPort, Reads, ReadStore, store_of
from substantiate.api.replay import NotRecorded, ReplaySessionUnknown, ReplayStore
from substantiate.api.schemas import (
    EXCERPT_CHARS,
    AnswerClaimOut,
    AnswerSentenceOut,
    AskIn,
    AskOut,
    CancelOut,
    CandidateOut,
    DecisionIn,
    DecisionOut,
    InvestigationDetailOut,
    InvestigationOut,
    ReviewClaimOut,
    ReviewOut,
    status_of,
)
from substantiate.api.service import (
    DailyCapReached,
    InvestigationNotFound,
    InvestigationService,
    NotAwaitingReview,
    SessionClosed,
    SessionNotFound,
)
from substantiate.domain.investigation import InvestigationRecord
from substantiate.llm.keys import MissingKeyError
from substantiate.orchestration.decisions import DecisionRefused
from substantiate.orchestration.state import question_ids
from substantiate.storage.views import EvidenceView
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


def _replay_ask(replay: ReplayStore, session_id: UUID, query: str) -> AskOut:
    """Replay mode: the question must be a recorded one. Nothing runs."""
    try:
        investigation_id = replay.ask(session_id, query)
    except ReplaySessionUnknown as error:
        raise HTTPException(status_code=404, detail="session not found") from error
    except NotRecorded as error:
        raise HTTPException(
            status_code=404,
            detail="Replay mode answers only the recorded questions. Ask one of those.",
        ) from error
    return AskOut(
        investigation_id=investigation_id, session_id=session_id, status="running"
    )


@router.post("/sessions/{session_id}/ask", status_code=status.HTTP_202_ACCEPTED)
async def ask(session_id: UUID, body: AskIn, now: Now, request: Request) -> AskOut:
    if request.app.state.kill_switch:
        # Checked first: while the switch is on, no question starts a run.
        raise HTTPException(status_code=503, detail="investigations are paused")
    if request.app.state.replay is not None:
        return _replay_ask(request.app.state.replay, session_id, body.query)
    key_check = request.app.state.key_check
    if key_check is not None:
        # Before accept: a refused ask reserves no spend and creates no investigation.
        try:
            key_check(body.keys.supplied() if body.keys else {})
        except MissingKeyError as error:
            raise HTTPException(status_code=422, detail=str(error)) from error
    service = get_service(request)
    supplied = body.keys.supplied() if body.keys else {}
    if service.queue_mode and (
        supplied
        or body.review
        or body.review_before_answer
        or body.low_cost
        or body.mode == "fast"
    ):
        # Checked before accept: a refused ask creates no investigation and reserves
        # no spend. Workers hold only server keys (ADR 0024).
        raise HTTPException(
            status_code=422,
            detail=(
                "queued runs use the server keys and take no review, low-cost or "
                "fast-mode options; ask without them"
            ),
        )
    try:
        investigation_id = await asyncio.to_thread(
            service.accept,
            session_id,
            body.query,
            now,
            {
                "source": body.source,
                "mode": body.mode,
                "review": body.review,
                "review_before_answer": body.review_before_answer,
                "low_cost": body.low_cost,
            },
        )
    except SessionNotFound as error:
        raise HTTPException(status_code=404, detail="session not found") from error
    except SessionClosed as error:
        raise HTTPException(status_code=409, detail="session is closed") from error
    except DailyCapReached as error:
        raise HTTPException(
            status_code=429, detail="daily spending cap reached; try again tomorrow"
        ) from error
    service.launch(
        investigation_id,
        session_id,
        body.query,
        body.source,
        review=body.review,
        review_before_answer=body.review_before_answer,
        low_cost=body.low_cost,
        time_gate=body.mode == "fast",
        keys=body.keys.supplied() if body.keys else None,
    )
    return AskOut(
        investigation_id=investigation_id, session_id=session_id, status="running"
    )


def _read(store: ReadStore, investigation_id: UUID) -> InvestigationRecord | None:
    with store.open() as port:
        return port.record(investigation_id)


def require_investigation(
    investigation_id: UUID,
    request: Request,
    session_id: Annotated[UUID, Header(alias=SESSION_HEADER)],
) -> InvestigationRecord:
    """Dependency: 404 before any response starts, including for the event stream.

    The caller must name the session the investigation belongs to. Any other session
    gets the same 404 as a missing investigation, so ids cannot be probed.
    """
    record = _read(store_of(request), investigation_id)
    if record is None or record.investigation.session_id != session_id:
        raise HTTPException(status_code=404, detail="investigation not found")
    return record


Found = Annotated[InvestigationRecord, Depends(require_investigation)]


@router.get("/investigations/{investigation_id}")
def get_investigation(
    record: Found, request: Request, reads: Reads
) -> InvestigationDetailOut:
    cap: Decimal | None = request.app.state.cost_cap_usd
    base = InvestigationOut.of(record, cost_cap_usd=cap)
    claims = _answer_claims(reads, record)
    by_id = {claim.id: claim for claim in claims}
    sentences = [
        AnswerSentenceOut(claim_id=claim_id, text=by_id[claim_id].text)
        for claim_id in record.answer_claim_ids
    ]
    supported = sum(1 for claim in claims if claim.verification_status == "supported")
    return InvestigationDetailOut(
        **base.model_dump(),
        claims=claims,
        sentences=sentences,
        supported_claims=supported,
        total_claims=len(claims),
    )


def _answer_claims(port: ReadPort, record: InvestigationRecord) -> list[AnswerClaimOut]:
    """Each claim with its supporting passages. Evidence is read once per passage."""
    pairs = port.claims(record.investigation.id)
    views: dict[UUID, EvidenceView] = {}
    for _, verdicts in pairs:
        for verdict in verdicts:
            if verdict.verification_status not in SUPPORTING:
                continue
            if verdict.evidence_id in views:
                continue
            view = port.evidence(verdict.evidence_id)
            if view is not None:
                views[verdict.evidence_id] = view
    return [AnswerClaimOut.of(claim, verdicts, views) for claim, verdicts in pairs]


@router.get("/investigations/{investigation_id}/review")
def get_review(record: Found, reads: Reads) -> ReviewOut:
    """The decision the run waits for: the claim, and each candidate passage with its
    verifier label. 404 when the run is not waiting."""
    state = reads.pending_state(record.investigation.id)
    request = state.get("review_request") if state is not None else None
    if state is None or request is None:
        raise HTTPException(status_code=404, detail="no review is pending")
    questions = question_ids(state)
    candidates = []
    for candidate in request.candidates:
        view = reads.evidence(candidate.evidence_id)
        candidates.append(
            CandidateOut(
                evidence_id=candidate.evidence_id,
                relationship_type=candidate.relationship_type.value,
                verification_status=candidate.verification_status.value,
                explanation=candidate.explanation,
                origin=view.source.origin if view else None,
                excerpt=view.evidence.content[:EXCERPT_CHARS] if view else "",
            )
        )
    claims = [
        ReviewClaimOut(
            id=claim.id,
            text=claim.text,
            verification_status=claim.verification_status.value,
        )
        for claim in state.get("claims", [])
        if claim.id not in questions
    ]
    return ReviewOut(
        key=request.key,
        reason=request.reason.value,
        claim_id=request.claim_id,
        claim_text=request.claim_text,
        candidates=candidates,
        claims=claims,
    )


@router.post(
    "/investigations/{investigation_id}/decisions",
    status_code=status.HTTP_202_ACCEPTED,
)
async def decide(
    record: Found,
    body: DecisionIn,
    now: Now,
    request: Request,
) -> DecisionOut:
    """Apply a person's decisions to a waiting run and resume it. Refused decisions
    change nothing. Replay holds finished runs only, so it refuses every decision."""
    if request.app.state.replay is not None:
        raise HTTPException(status_code=409, detail="replay is read-only")
    if request.app.state.kill_switch:
        raise HTTPException(status_code=503, detail="investigations are paused")
    key_check = request.app.state.key_check
    if key_check is not None:
        # Before the decision is applied: a resume with a missing base key changes
        # nothing, and the run stays waiting until the key is given (task 11.4).
        try:
            key_check(body.keys.supplied() if body.keys else {})
        except MissingKeyError as error:
            # The names let the client ask only for the keys that are missing.
            detail = {"message": str(error), "missing": list(error.variables)}
            raise HTTPException(status_code=422, detail=detail) from error
    service = get_service(request)
    investigation_id = record.investigation.id
    session_id = record.investigation.session_id
    try:
        state, source = await asyncio.to_thread(
            service.decide, investigation_id, session_id, body.actions, now
        )
    except SessionNotFound as error:
        raise HTTPException(status_code=404, detail="session not found") from error
    except InvestigationNotFound as error:
        raise HTTPException(
            status_code=404, detail="investigation not found"
        ) from error
    except SessionClosed as error:
        raise HTTPException(status_code=409, detail="session is closed") from error
    except NotAwaitingReview as error:
        raise HTTPException(
            status_code=409, detail="the investigation is not waiting for a review"
        ) from error
    except DecisionRefused as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    service.resume(
        investigation_id,
        session_id,
        state,
        source,
        keys=body.keys.supplied() if body.keys else None,
    )
    return DecisionOut(investigation_id=investigation_id, status="running")


@router.post(
    "/investigations/{investigation_id}/cancel",
    status_code=status.HTTP_202_ACCEPTED,
)
async def cancel(record: Found, request: Request) -> CancelOut:
    """Stop a running investigation at its next node. Spend already made is kept.

    Allowed while the kill switch is on: stopping a run never starts spend. The run
    ends as `cancelled` at its next node boundary, or at once if it is paused.
    """
    if request.app.state.replay is not None:
        raise HTTPException(status_code=409, detail="replay is read-only")
    service = get_service(request)
    investigation_id = record.investigation.id
    accepted = await asyncio.to_thread(service.request_cancel, investigation_id)
    if not accepted:
        raise HTTPException(status_code=409, detail="investigation is not running")
    return CancelOut(investigation_id=investigation_id, status="cancel_requested")


def _progress(record: InvestigationRecord) -> dict[str, object]:
    return {
        "status": status_of(record),
        "stage": record.stage,
        "steps": record.steps,
        # A node start changes no other field, so the count tells the stream about it.
        "activity_count": len(record.activity),
    }


@router.get(
    "/investigations/{investigation_id}/events", response_class=EventSourceResponse
)
async def follow(record: Found, request: Request) -> AsyncGenerator[ServerSentEvent]:
    """Server-sent progress: one event per change, then `done` at the end."""
    investigation_id = record.investigation.id
    store = store_of(request)
    loop = asyncio.get_running_loop()
    deadline = loop.time() + MAX_STREAM_SECONDS
    last: dict[str, object] | None = None
    while True:
        current = _progress(record)
        if current != last:
            yield ServerSentEvent(data=current, event="progress", id=str(record.steps))
            last = current
        if status_of(record) != "running":
            # A run waiting for a person also ends the stream.
            yield ServerSentEvent(data=current, event="done")
            return
        if loop.time() > deadline:
            yield ServerSentEvent(data=current, event="timeout")
            return
        await asyncio.sleep(POLL_SECONDS)
        fresh = await asyncio.to_thread(_read, store, investigation_id)
        if fresh is None:
            return
        record = fresh
