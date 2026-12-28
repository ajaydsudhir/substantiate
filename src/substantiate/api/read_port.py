"""The read side of the API: what the routes need from stored investigations.

Routes read through a `ReadStore`. The default is the SQL store (PostgreSQL). The
replay store (step 266) serves recorded investigations from files and opens no
database. Writes stay in the service and the session routes.
"""

from collections.abc import Generator
from contextlib import AbstractContextManager, contextmanager
from typing import Annotated, Protocol
from uuid import UUID

from fastapi import Depends, HTTPException, Request
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from substantiate.api.service import pending_state
from substantiate.domain.claims import Claim, EvidenceRelationship
from substantiate.domain.investigation import InvestigationRecord, TraceEvent
from substantiate.orchestration.state import InvestigationState
from substantiate.storage.session_repository import SessionRepository
from substantiate.storage.views import EvidenceView, evidence_view


class ReadPort(Protocol):
    """One request's view of stored investigations."""

    def record(self, investigation_id: UUID) -> InvestigationRecord | None: ...

    def claims(
        self, investigation_id: UUID
    ) -> list[tuple[Claim, list[EvidenceRelationship]]]: ...

    def trace(self, investigation_id: UUID) -> list[TraceEvent]: ...

    def evidence(self, evidence_id: UUID) -> EvidenceView | None: ...

    def pending_state(self, investigation_id: UUID) -> InvestigationState | None:
        """The state of a run waiting for a person, or None."""
        ...


class ReadStore(Protocol):
    def open(self) -> AbstractContextManager[ReadPort]: ...


class _SqlReadPort:
    def __init__(self, db: Session) -> None:
        self._db = db
        self._repo = SessionRepository(db)

    def record(self, investigation_id: UUID) -> InvestigationRecord | None:
        return self._repo.get_record(investigation_id)

    def claims(
        self, investigation_id: UUID
    ) -> list[tuple[Claim, list[EvidenceRelationship]]]:
        return self._repo.list_claims(investigation_id)

    def trace(self, investigation_id: UUID) -> list[TraceEvent]:
        return self._repo.list_trace(investigation_id)

    def evidence(self, evidence_id: UUID) -> EvidenceView | None:
        return evidence_view(self._db, evidence_id)

    def pending_state(self, investigation_id: UUID) -> InvestigationState | None:
        return pending_state(self._repo, investigation_id)


class SqlReadStore:
    """Reads from PostgreSQL: one session per open, closed when the request ends."""

    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    @contextmanager
    def open(self) -> Generator[ReadPort]:
        with Session(self._engine) as db:
            yield _SqlReadPort(db)


def store_of(request: Request) -> ReadStore:
    store: ReadStore | None = request.app.state.store
    if store is None:
        raise HTTPException(status_code=503, detail="database is not configured")
    return store


def read_port(request: Request) -> Generator[ReadPort]:
    """Dependency: one read port per request, for the length of the request."""
    with store_of(request).open() as port:
        yield port


Reads = Annotated[ReadPort, Depends(read_port)]
