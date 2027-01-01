"""Runs investigations in the background and keeps their state in Postgres.

The request that asks a question returns at once. The run goes on as an asyncio
task in this process, and every finished graph node is written to the database,
so any request can read progress. Nothing is held only in memory except the task
handles, which keep the tasks alive until they end. A restart drops runs that were
still going; their rows stay "running" and are reported as such.
"""

import asyncio
import threading
from collections.abc import Callable, Mapping, Sequence
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

import structlog
from pydantic import JsonValue
from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session

from substantiate.domain.budget import day_has_room
from substantiate.domain.investigation import Investigation, InvestigationStatus
from substantiate.domain.review import ReviewAction
from substantiate.llm.keys import MissingKeyError
from substantiate.logging_setup import bind_log_ids
from substantiate.orchestration.decisions import apply_decision
from substantiate.orchestration.run import (
    CancelledRun,
    InvestigationResult,
    PausedRun,
    RunOutcome,
)
from substantiate.orchestration.snapshot import decode, encode
from substantiate.orchestration.state import InvestigationState
from substantiate.storage import jobs
from substantiate.storage.session_repository import SessionRepository

log = structlog.get_logger()

# Transaction-scoped Postgres advisory lock taken by every admission (ADR 0024, 7.3).
ADMISSION_LOCK_KEY = 7_301


# Runs the graph for one question, or resumes a paused run when `resume` is passed.
# The service passes the investigation id it created, so the claims and trace it
# stores point at the right row. The keyword arguments `review`,
# `review_before_answer` and `resume` are passed only when set, so a runner that does
# not review still takes the plain five arguments.
RunInvestigation = Callable[..., RunOutcome]


class SessionNotFound(Exception):
    """No session has this id."""


class SessionClosed(Exception):
    """The session was closed. A closed session takes no new questions."""


class DailyCapReached(Exception):
    """Starting another run could take the day's spending past its cap."""


class InvestigationNotFound(Exception):
    """No investigation with this id belongs to this session."""


class NotAwaitingReview(Exception):
    """The investigation is not paused for a decision."""


class InvestigationService:
    """`run_cap_usd` and `daily_cap_usd` set the spending limits. Without them the
    service admits every question. The limits hold for one process: the admission
    check and the insert run under one lock."""

    def __init__(
        self,
        engine: Engine,
        run: RunInvestigation,
        *,
        run_cap_usd: Decimal | None = None,
        daily_cap_usd: Decimal | None = None,
        admission: threading.Lock | None = None,
        review_search_limit: int = 2,
        queue_mode: bool = False,
    ) -> None:
        """`admission` is shared with the session close route, so a close and an
        ask cannot interleave. The app passes its lock; without one, the service
        makes its own. `review_search_limit` caps the search requests a run's reviewer
        may make (ADR 0018)."""
        self._engine = engine
        self._run = run
        self._run_cap = run_cap_usd
        self._daily_cap = daily_cap_usd
        self._admission = admission or threading.Lock()
        self._search_limit = review_search_limit
        self._queue_mode = queue_mode
        self._tasks: set[asyncio.Task[None]] = set()

    @property
    def queue_mode(self) -> bool:
        """True when runs go to worker processes (ADR 0024), not this process."""
        return self._queue_mode

    def accept(
        self,
        session_id: UUID,
        query: str,
        now: datetime,
        options: dict[str, JsonValue] | None = None,
    ) -> UUID:
        """Check the session, renew its expiry clock and record a running investigation.

        Synchronous: run it in a thread from async code. Launch the run with
        `launch` afterwards.
        """
        investigation_id = uuid4()
        with self._admission, Session(self._engine) as db:
            # Every process admits runs one at a time, not only this one: the cap check
            # reads the other processes' open runs. Released at commit.
            db.execute(select(func.pg_advisory_xact_lock(ADMISSION_LOCK_KEY)))
            repo = SessionRepository(db)
            record = repo.get_session(session_id, for_update=True)
            if record is None:
                raise SessionNotFound(str(session_id))
            if not record.is_open:
                raise SessionClosed(str(session_id))
            self._check_daily_cap(repo, now)
            repo.touch(session_id, now)
            repo.add_investigation(
                Investigation(
                    id=investigation_id,
                    session_id=session_id,
                    query=query,
                    status=InvestigationStatus.RUNNING,
                    created_at=now,
                    options=options or {},
                )
            )
            db.commit()
        return investigation_id

    def _check_daily_cap(self, repo: SessionRepository, now: datetime) -> None:
        if self._run_cap is None or self._daily_cap is None:
            return
        start = now.astimezone(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
        spent, open_runs = repo.day_commitment(start)
        if not day_has_room(
            spent_usd=spent,
            open_runs=open_runs,
            run_cap_usd=self._run_cap,
            daily_cap_usd=self._daily_cap,
        ):
            raise DailyCapReached(str(self._daily_cap))

    def decide(
        self,
        investigation_id: UUID,
        session_id: UUID,
        actions: Sequence[ReviewAction],
        now: datetime,
    ) -> tuple[InvestigationState, str]:
        """Check and apply a person's decisions to a paused run, then mark it resumed.

        Synchronous: run it in a thread. Returns the state to resume from and the source
        the run searches with; the caller launches it with `resume`. Nothing is written
        when a decision is refused.
        """
        with self._admission, Session(self._engine) as db:
            repo = SessionRepository(db)
            record = repo.get_session(session_id, for_update=True)
            if record is None:
                raise SessionNotFound(str(session_id))
            if not record.is_open:
                raise SessionClosed(str(session_id))
            found = repo.get_record(investigation_id)
            if found is None or found.investigation.session_id != session_id:
                raise InvestigationNotFound(str(investigation_id))
            saved = repo.load_pause(investigation_id)
            if saved is None:
                raise NotAwaitingReview(str(investigation_id))
            state = _restore(saved)
            source = str(saved["source"])
            prepared = apply_decision(
                state,
                actions,
                session_id=session_id,
                at=now,
                search_limit=self._search_limit,
            )
            repo.clear_pause(investigation_id)
            repo.touch(session_id, now)
            db.commit()
        return prepared, source

    def enqueue(self, investigation_id: UUID, source: str) -> None:
        """Queue mode: add the run's job. A worker reads the question from its
        investigation row and runs it with the server keys."""
        with Session(self._engine) as db:
            jobs.enqueue(db, investigation_id, source, datetime.now(UTC))
            db.commit()

    def launch(
        self,
        investigation_id: UUID,
        session_id: UUID,
        query: str,
        source: str = "all",
        *,
        review: bool = False,
        review_before_answer: bool = False,
        low_cost: bool = False,
        time_gate: bool = False,
        keys: Mapping[str, str] | None = None,
    ) -> None:
        """Start the run as a background task, or in queue mode hand it to a worker.
        Must be called inside a running loop in in-process mode."""
        if self._queue_mode:
            # The route refused review, low-cost and UI keys before accept, so only
            # the question and the scope travel to the worker.
            self.enqueue(investigation_id, source)
            return
        task = asyncio.create_task(
            self._execute(
                investigation_id,
                session_id,
                query,
                source,
                review=review,
                review_before_answer=review_before_answer,
                low_cost=low_cost,
                time_gate=time_gate,
                keys=keys,
            )
        )
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    def resume(
        self,
        investigation_id: UUID,
        session_id: UUID,
        state: InvestigationState,
        source: str,
        *,
        keys: Mapping[str, str] | None = None,
    ) -> None:
        """Continue a run from the state `decide` returned, as a background task."""
        task = asyncio.create_task(
            self._execute(
                investigation_id,
                session_id,
                state["query"],
                source,
                review=bool(state.get("review_enabled")),
                review_before_answer=bool(state.get("review_before_answer")),
                resume=state,
                keys=keys,
            )
        )
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def _execute(
        self,
        investigation_id: UUID,
        session_id: UUID,
        query: str,
        source: str,
        *,
        review: bool = False,
        review_before_answer: bool = False,
        low_cost: bool = False,
        time_gate: bool = False,
        keys: Mapping[str, str] | None = None,
        resume: InvestigationState | None = None,
    ) -> None:
        bind_log_ids(investigation_id=str(investigation_id))

        def on_stage(event: dict[str, Any]) -> None:
            self._write(
                lambda repo: repo.record_event(
                    investigation_id, event, now=datetime.now(UTC)
                )
            )

        try:
            options: dict[str, Any] = {}
            if review:
                options["review"] = True
            if review_before_answer:
                options["review_before_answer"] = True
            if low_cost:
                options["low_cost"] = True
            if time_gate:
                options["time_gate"] = True
            if keys:
                options["keys"] = dict(keys)
            if resume is not None:
                options["resume"] = resume
            outcome = await asyncio.to_thread(
                self._run,
                investigation_id,
                session_id,
                query,
                on_stage,
                source,
                cancelled=lambda: self._cancel_requested(investigation_id),
                **options,
            )
            if isinstance(outcome, CancelledRun):
                await asyncio.to_thread(
                    self._write,
                    lambda repo: cancel_run(repo, investigation_id, outcome),
                )
                log.info("investigation cancelled")
                return
            if isinstance(outcome, PausedRun):
                await asyncio.to_thread(
                    self._write,
                    lambda repo: pause_run(repo, investigation_id, source, outcome),
                )
                log.info(
                    "investigation paused for review", reason=outcome.request.reason
                )
                return
            await asyncio.to_thread(
                self._write, lambda repo: store_result(repo, investigation_id, outcome)
            )
        except Exception as error:
            reason = type(error).__name__
            if isinstance(error, MissingKeyError):
                # Names variables only, so it is safe as the stored reason.
                reason = str(error)
            log.warning("investigation failed", reason=reason)
            await asyncio.to_thread(
                self._write,
                lambda repo: repo.fail(
                    investigation_id,
                    reason,
                    reserved_usd=self._run_cap or Decimal(0),
                ),
            )

    def request_cancel(self, investigation_id: UUID) -> bool:
        """Ask a running investigation to stop at its next node. False if it is not
        running. A queued run is cancelled when a worker claims it."""
        with Session(self._engine) as db:
            accepted = SessionRepository(db).request_cancel(investigation_id)
            db.commit()
        return accepted

    def _cancel_requested(self, investigation_id: UUID) -> bool:
        with Session(self._engine) as db:
            return SessionRepository(db).cancel_requested(investigation_id)

    def _write(self, action: Callable[[SessionRepository], Any]) -> None:
        with Session(self._engine) as db:
            action(SessionRepository(db))
            db.commit()


def store_result(
    repo: SessionRepository, investigation_id: UUID, result: InvestigationResult
) -> None:
    repo.finish(
        investigation_id,
        answer=result.answer,
        answer_status=result.answer_status.value,
        gaps=result.gaps,
        spent_usd=result.spent.cost_usd,
        claims=result.claims,
        relationships=result.relationships,
        trace=result.trace,
        answer_claim_ids=result.answer_claim_ids,
        answer_confidence=result.answer_confidence,
    )


def cancel_run(
    repo: SessionRepository, investigation_id: UUID, cancelled: CancelledRun
) -> None:
    """Record a stopped run. The spend of the nodes that finished is kept."""
    repo.cancel(investigation_id, cancelled.spent.cost_usd)


def pause_run(
    repo: SessionRepository,
    investigation_id: UUID,
    source: str,
    paused: PausedRun,
) -> None:
    """Save a paused run: its whole state, and the source it searches with."""
    spent = paused.state["spent"].cost_usd
    repo.save_pause(
        investigation_id,
        {"source": source, "state": encode(paused.state)},
        spent,
    )


def _restore(saved: dict[str, Any]) -> InvestigationState:
    state: InvestigationState = decode(saved["state"])
    return state


def pending_state(
    repo: SessionRepository, investigation_id: UUID
) -> InvestigationState | None:
    """The state of a run waiting for a decision, or None if it is not waiting."""
    saved = repo.load_pause(investigation_id)
    return None if saved is None else _restore(saved)
