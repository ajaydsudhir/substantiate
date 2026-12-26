"""What the day's spending cap reads: answered spend, and open or failed runs."""

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import UUID, uuid4

import pytest
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from substantiate.domain.investigation import Investigation, InvestigationStatus
from substantiate.storage.session_repository import SessionBusy, SessionRepository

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
    _investigation(repo, sid, DAY_START + timedelta(hours=2), "running")
    _investigation(repo, sid, DAY_START - timedelta(hours=1), "running")  # yesterday
    session.commit()

    spent, open_runs = repo.day_commitment(DAY_START)

    assert spent == Decimal(0)
    assert open_runs == 2


def test_failed_run_keeps_its_reserved_cap_for_the_day(session: Session) -> None:
    repo = SessionRepository(session)
    sid = uuid4()
    repo.open_session(sid, DAY_START)
    failed = uuid4()
    _investigation(repo, sid, DAY_START + timedelta(hours=1), "running")
    repo.add_investigation(
        Investigation(
            id=failed,
            session_id=sid,
            query="q",
            status=InvestigationStatus.RUNNING,
            created_at=DAY_START + timedelta(hours=2),
        )
    )
    repo.fail(failed, "RuntimeError", reserved_usd=Decimal("0.50"))
    session.commit()

    spent, open_runs = repo.day_commitment(DAY_START)

    assert spent == Decimal("0.50")
    assert open_runs == 1


def test_closing_a_session_keeps_its_spend_in_the_day_total(session: Session) -> None:
    # Regression: purge deleted finished runs, so their spend left the daily total.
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
            created_at=DAY_START + timedelta(hours=1),
        )
    )
    repo.finish(
        investigation_id,
        answer="a",
        answer_status="strong",
        gaps=[],
        spent_usd=Decimal("0.30"),
        claims=[],
        relationships=[],
        trace=[],
        answer_claim_ids=[],
        answer_confidence="none",
    )
    session.commit()

    purged = repo.close(sid, DAY_START + timedelta(hours=2))
    session.commit()

    assert purged == 1
    assert repo.day_commitment(DAY_START) == (Decimal("0.30"), 0)


def test_close_is_refused_while_a_question_runs(session: Session) -> None:
    # Regression: a purge could drop a running investigation before its spend landed.
    repo = SessionRepository(session)
    sid = uuid4()
    repo.open_session(sid, DAY_START)
    _investigation(repo, sid, DAY_START + timedelta(hours=1), "running")
    session.commit()

    with pytest.raises(SessionBusy):
        repo.close(sid, DAY_START + timedelta(hours=2))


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
        answer_claim_ids=[],
        answer_confidence="none",
    )
    session.commit()

    spent, open_runs = repo.day_commitment(DAY_START)

    assert spent == Decimal("0.123456")
    assert open_runs == 0
