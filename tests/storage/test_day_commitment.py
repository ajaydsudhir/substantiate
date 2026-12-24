"""What the day's spending cap reads: answered spend, and open or failed runs."""

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import UUID, uuid4

import pytest
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from substantiate.domain.investigation import Investigation, InvestigationStatus
from substantiate.storage.session_repository import SessionRepository

DAY_START = datetime(2026, 12, 23, 0, 0, tzinfo=UTC)


@pytest.fixture
def session(migrated_engine: Engine) -> Iterator[Session]:
    with Session(migrated_engine) as db:
        yield db
        db.rollback()


def _investigation(
    repo: SessionRepository, session_id: UUID, created: datetime, status: str
) -> None:
    repo.add_investigation(
        Investigation(
            id=uuid4(),
            session_id=session_id,
            query="q",
            status=InvestigationStatus(status),
            created_at=created,
        )
    )


def test_day_commitment_reads_only_today(session: Session) -> None:
    repo = SessionRepository(session)
    sid = uuid4()
    repo.open_session(sid, DAY_START)
    _investigation(repo, sid, DAY_START + timedelta(hours=1), "running")
    _investigation(repo, sid, DAY_START + timedelta(hours=2), "failed")
    _investigation(repo, sid, DAY_START - timedelta(hours=1), "running")  # yesterday
    session.commit()

    spent, open_runs = repo.day_commitment(DAY_START)

    assert spent == Decimal(0)
    assert open_runs == 2


def test_answered_runs_add_their_recorded_spend(session: Session) -> None:
    repo = SessionRepository(session)
    sid = uuid4()
    repo.open_session(sid, DAY_START)
    investigation_id = uuid4()
    repo.add_investigation(
        Investigation(
            id=investigation_id,
            session_id=sid,
            query="q",
            status=InvestigationStatus.RUNNING,
            created_at=DAY_START + timedelta(hours=3),
        )
    )
    repo.finish(
        investigation_id,
        answer="a",
        answer_status="strong",
        gaps=[],
        spent_usd=Decimal("0.123456"),
        claims=[],
        relationships=[],
        trace=[],
    )
    session.commit()

    spent, open_runs = repo.day_commitment(DAY_START)

    assert spent == Decimal("0.123456")
    assert open_runs == 0
