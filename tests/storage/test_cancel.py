from datetime import UTC, datetime
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from substantiate.domain.investigation import Investigation, InvestigationStatus
from substantiate.storage.orm import DailySpendRow, InvestigationRow
from substantiate.storage.session_repository import SessionRepository

T0 = datetime(2026, 12, 31, 12, 0, tzinfo=UTC)


def _running(engine: Engine) -> UUID:
    with Session(engine) as db:
        repo = SessionRepository(db)
        session_id = uuid4()
        repo.open_session(session_id, T0)
        investigation_id = uuid4()
        repo.add_investigation(
            Investigation(
                id=investigation_id, session_id=session_id, query="q", created_at=T0
            )
        )
        db.commit()
    return investigation_id


def _row(engine: Engine, investigation_id: UUID) -> InvestigationRow:
    with Session(engine) as db:
        row = db.get(InvestigationRow, investigation_id)
        assert row is not None
        db.expunge(row)
        return row


def test_request_cancel_on_running_run_sets_flag_without_ending_it(
    migrated_engine: Engine,
) -> None:
    investigation_id = _running(migrated_engine)
    with Session(migrated_engine) as db:
        repo = SessionRepository(db)
        assert repo.request_cancel(investigation_id)
        assert repo.cancel_requested(investigation_id)
        db.commit()
    assert _row(migrated_engine, investigation_id).status == "running"


def test_cancel_keeps_spend_and_commits_it_to_the_day(
    migrated_engine: Engine,
) -> None:
    investigation_id = _running(migrated_engine)
    with Session(migrated_engine) as db:
        SessionRepository(db).cancel(investigation_id, Decimal("0.07"))
        db.commit()

    row = _row(migrated_engine, investigation_id)
    assert row.status == InvestigationStatus.CANCELLED.value
    assert row.spent_usd == Decimal("0.07")
    with Session(migrated_engine) as db:
        committed = db.scalars(select(DailySpendRow.committed_usd)).all()
    assert Decimal("0.07") in committed


def test_paused_run_is_cancelled_at_once_with_its_pause_spend(
    migrated_engine: Engine,
) -> None:
    investigation_id = _running(migrated_engine)
    with Session(migrated_engine) as db:
        repo = SessionRepository(db)
        repo.save_pause(investigation_id, {"step": 1}, Decimal("0.03"))
        assert repo.request_cancel(investigation_id)
        db.commit()

    row = _row(migrated_engine, investigation_id)
    assert row.status == "cancelled"
    assert row.spent_usd == Decimal("0.03")
    assert row.review_snapshot is None


def test_request_cancel_refused_once_run_has_ended(migrated_engine: Engine) -> None:
    investigation_id = _running(migrated_engine)
    with Session(migrated_engine) as db:
        repo = SessionRepository(db)
        repo.cancel(investigation_id, Decimal(0))
        assert not repo.request_cancel(investigation_id)
        db.commit()
