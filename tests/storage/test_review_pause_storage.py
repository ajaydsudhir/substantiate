"""Step 253 storage: a paused run keeps its snapshot, and spend is committed once.

A paused run stays RUNNING, so it keeps its session slot. Pausing commits nothing to
the day ledger; finishing commits the run's total once (no double count).
"""

from collections.abc import Iterator
from datetime import UTC, datetime
from decimal import Decimal
from uuid import UUID, uuid4

import pytest
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from substantiate.domain.budget import Limits
from substantiate.domain.investigation import Investigation, InvestigationStatus
from substantiate.orchestration.snapshot import decode, encode
from substantiate.orchestration.state import initial_state
from substantiate.storage.session_repository import SessionRepository

DAY_START = datetime(2026, 12, 27, 0, 0, tzinfo=UTC)
SNAPSHOT = {"iteration": 1, "reviewed": [], "spent": {"cost_usd": "0.40"}}


@pytest.fixture
def session(migrated_engine: Engine) -> Iterator[Session]:
    with Session(migrated_engine) as db:
        yield db
        db.rollback()


def _running(repo: SessionRepository) -> UUID:
    investigation = Investigation(
        id=uuid4(),
        session_id=uuid4(),
        query="Does tool X support JSON?",
        status=InvestigationStatus.RUNNING,
        created_at=datetime(2026, 12, 27, 9, 0, tzinfo=UTC),
    )
    repo.add_investigation(investigation)
    return investigation.id


def _finish(repo: SessionRepository, investigation_id: UUID, spent: Decimal) -> bool:
    return repo.finish(
        investigation_id,
        answer="Tool X supports JSON.",
        answer_status="strong",
        gaps=[],
        spent_usd=spent,
        claims=[],
        relationships=[],
        trace=[],
        answer_claim_ids=[],
        answer_confidence="high",
    )


def test_a_paused_run_keeps_its_snapshot_and_stays_running(session: Session) -> None:
    repo = SessionRepository(session)
    investigation_id = _running(repo)

    assert repo.save_pause(investigation_id, SNAPSHOT, Decimal("0.40")) is True

    assert repo.load_pause(investigation_id) == SNAPSHOT
    record = repo.get_record(investigation_id)
    assert record is not None
    assert repo.day_commitment(DAY_START)[1] == 1, "still holds its session slot"


def test_a_real_state_survives_the_database_round_trip(session: Session) -> None:
    repo = SessionRepository(session)
    investigation_id = _running(repo)
    state = initial_state(
        investigation_id=investigation_id,
        session_id=uuid4(),
        query="Does tool X support JSON?",
        limits=Limits(
            max_tokens=1000,
            max_cost_usd=Decimal("1.50"),
            max_calls=10,
            max_seconds=60.0,
        ),
        iteration_limit=3,
        review=True,
    )

    repo.save_pause(investigation_id, encode(dict(state)), Decimal("0.40"))
    session.commit()
    restored = decode(repo.load_pause(investigation_id))

    assert restored == dict(state)


def test_pausing_commits_nothing_to_the_day_total(session: Session) -> None:
    repo = SessionRepository(session)
    investigation_id = _running(repo)
    before = repo.day_commitment(DAY_START)

    repo.save_pause(investigation_id, SNAPSHOT, Decimal("0.40"))

    assert repo.day_commitment(DAY_START) == before


def test_finishing_a_paused_run_commits_its_total_once(session: Session) -> None:
    repo = SessionRepository(session)
    investigation_id = _running(repo)
    repo.save_pause(investigation_id, SNAPSHOT, Decimal("0.40"))

    assert _finish(repo, investigation_id, Decimal("0.40"))

    assert repo.load_pause(investigation_id) is None
    assert repo.day_commitment(DAY_START) == (Decimal("0.40"), 0)


def test_a_finished_run_cannot_be_paused(session: Session) -> None:
    repo = SessionRepository(session)
    investigation_id = _running(repo)
    _finish(repo, investigation_id, Decimal("0.10"))

    assert repo.save_pause(investigation_id, SNAPSHOT, Decimal("0.40")) is False
    assert repo.load_pause(investigation_id) is None


def test_a_failed_run_drops_its_snapshot(session: Session) -> None:
    repo = SessionRepository(session)
    investigation_id = _running(repo)
    repo.save_pause(investigation_id, SNAPSHOT, Decimal("0.40"))

    repo.fail(investigation_id, "WorkerTimeout", reserved_usd=Decimal("0.50"))

    assert repo.load_pause(investigation_id) is None


def test_closing_a_paused_session_commits_its_spend_once(session: Session) -> None:
    repo = SessionRepository(session)
    session_id = uuid4()
    repo.open_session(session_id, datetime(2026, 12, 27, 9, 0, tzinfo=UTC))
    investigation_id = uuid4()
    repo.add_investigation(
        Investigation(
            id=investigation_id,
            session_id=session_id,
            query="Does tool X support JSON?",
            status=InvestigationStatus.RUNNING,
            created_at=datetime(2026, 12, 27, 9, 0, tzinfo=UTC),
        )
    )
    repo.save_pause(investigation_id, SNAPSHOT, Decimal("0.25"))

    purged = repo.close(session_id, datetime(2026, 12, 27, 9, 30, tzinfo=UTC))

    assert purged == 1
    assert repo.day_commitment(DAY_START) == (Decimal("0.25"), 0)
    assert repo.get_record(investigation_id) is None
