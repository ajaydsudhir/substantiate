"""The agent of a trace event is stored and read back (task 11.1). Needs Postgres."""

from collections.abc import Iterator
from datetime import UTC, datetime
from decimal import Decimal
from uuid import uuid4

import pytest
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from substantiate.domain.investigation import (
    AgentName,
    Investigation,
    Stage,
    TraceEvent,
)
from substantiate.storage.session_repository import SessionRepository


@pytest.fixture
def session(migrated_engine: Engine) -> Iterator[Session]:
    with Session(migrated_engine) as db:
        yield db
        db.rollback()


def _investigation(repo: SessionRepository) -> Investigation:
    investigation = Investigation(
        id=uuid4(),
        session_id=uuid4(),
        query="Who decided this?",
        created_at=datetime(2026, 12, 31, 9, 0, tzinfo=UTC),
    )
    repo.add_investigation(investigation)
    return investigation


def test_the_agent_of_each_event_is_read_back(session: Session) -> None:
    repo = SessionRepository(session)
    investigation = _investigation(repo)
    repo.add_trace_event(
        TraceEvent(
            id=uuid4(),
            investigation_id=investigation.id,
            sequence=0,
            stage=Stage.VERIFY,
            decision={"verified": 1},
            cost_usd=Decimal("0.01"),
            agent=AgentName.VERIFIER,
        )
    )

    [event] = repo.list_trace(investigation.id)

    assert event.agent is AgentName.VERIFIER
    assert event.cost_usd == Decimal("0.01")


def test_an_event_with_no_agent_reads_back_as_none(session: Session) -> None:
    repo = SessionRepository(session)
    investigation = _investigation(repo)
    repo.add_trace_event(
        TraceEvent(
            id=uuid4(),
            investigation_id=investigation.id,
            sequence=0,
            stage=Stage.PLAN,
            decision={},
        )
    )

    [event] = repo.list_trace(investigation.id)

    assert event.agent is None
