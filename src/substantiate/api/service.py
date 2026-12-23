"""Runs investigations in the background and keeps their state in Postgres.

The request that asks a question returns at once. The run goes on as an asyncio
task in this process, and every finished graph node is written to the database,
so any request can read progress. Nothing is held only in memory except the task
handles, which keep the tasks alive until they end. A restart drops runs that were
still going; their rows stay "running" and are reported as such.
"""

import asyncio
from collections.abc import Callable
from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

import structlog
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from substantiate.domain.investigation import Investigation, InvestigationStatus
from substantiate.logging_setup import bind_log_ids
from substantiate.orchestration.run import InvestigationResult, StageSink
from substantiate.storage.session_repository import SessionRepository

log = structlog.get_logger()

# Runs the graph for one question. The service passes the investigation id it
# created, so the claims and trace it stores point at the right row.
RunInvestigation = Callable[[UUID, UUID, str, StageSink], InvestigationResult]


class SessionNotFound(Exception):
    """No session has this id."""


class SessionClosed(Exception):
    """The session was closed. A closed session takes no new questions."""


class InvestigationService:
    def __init__(self, engine: Engine, run: RunInvestigation) -> None:
        self._engine = engine
        self._run = run
        self._tasks: set[asyncio.Task[None]] = set()

    def accept(self, session_id: UUID, query: str, now: datetime) -> UUID:
        """Check the session, renew its expiry clock and record a running investigation.

        Synchronous: run it in a thread from async code. Launch the run with
        `launch` afterwards.
        """
        investigation_id = uuid4()
        with Session(self._engine) as db:
            repo = SessionRepository(db)
            record = repo.get_session(session_id)
            if record is None:
                raise SessionNotFound(str(session_id))
            if not record.is_open:
                raise SessionClosed(str(session_id))
            repo.touch(session_id, now)
            repo.add_investigation(
                Investigation(
                    id=investigation_id,
                    session_id=session_id,
                    query=query,
                    status=InvestigationStatus.RUNNING,
                    created_at=now,
                )
            )
            db.commit()
        return investigation_id

    def launch(self, investigation_id: UUID, session_id: UUID, query: str) -> None:
        """Start the run as a background task. Must be called inside a running loop."""
        task = asyncio.create_task(self._execute(investigation_id, session_id, query))
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def wait_idle(self) -> None:
        """Wait for every launched run to end. Used by tests and shutdown."""
        while self._tasks:
            await asyncio.gather(*list(self._tasks), return_exceptions=True)

    async def _execute(
        self, investigation_id: UUID, session_id: UUID, query: str
    ) -> None:
        bind_log_ids(investigation_id=str(investigation_id))

        def on_stage(stage: str) -> None:
            self._write(lambda repo: repo.record_stage(investigation_id, stage))

        try:
            result = await asyncio.to_thread(
                self._run, investigation_id, session_id, query, on_stage
            )
            await asyncio.to_thread(
                self._write, lambda repo: _store(repo, investigation_id, result)
            )
        except Exception as error:
            reason = type(error).__name__
            log.warning("investigation failed", reason=reason)
            await asyncio.to_thread(
                self._write, lambda repo: repo.fail(investigation_id, reason)
            )

    def _write(self, action: Callable[[SessionRepository], Any]) -> None:
        with Session(self._engine) as db:
            action(SessionRepository(db))
            db.commit()


def _store(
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
    )
