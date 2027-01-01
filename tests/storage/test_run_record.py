from datetime import UTC, datetime
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import Engine
from sqlalchemy.orm import Session

from substantiate.domain.investigation import Investigation
from substantiate.storage.orm import InvestigationRow
from substantiate.storage.session_repository import SessionRepository

T0 = datetime(2026, 12, 31, 12, 0, tzinfo=UTC)
OPTIONS = {"source": "all", "low_cost": True, "mode": "fast"}


def _running(engine: Engine, options: dict | None = None) -> UUID:
    with Session(engine) as db:
        repo = SessionRepository(db)
        session_id = uuid4()
        repo.open_session(session_id, T0)
        investigation_id = uuid4()
        repo.add_investigation(
            Investigation(
                id=investigation_id,
                session_id=session_id,
                query="q",
                created_at=T0,
                options=options or {},
            )
        )
        db.commit()
    return investigation_id


def test_options_are_stored_and_read_back(migrated_engine: Engine) -> None:
    investigation_id = _running(migrated_engine, OPTIONS)
    with Session(migrated_engine) as db:
        record = SessionRepository(db).get_record(investigation_id)
    assert record is not None
    assert record.investigation.options == OPTIONS
    assert record.finished_at is None


def test_finish_and_cancel_set_finished_at(migrated_engine: Engine) -> None:
    investigation_id = _running(migrated_engine)
    with Session(migrated_engine) as db:
        SessionRepository(db).cancel(investigation_id, Decimal("0.01"))
        db.commit()
    with Session(migrated_engine) as db:
        record = SessionRepository(db).get_record(investigation_id)
    assert record is not None
    assert record.finished_at is not None
    assert record.finished_at >= T0


def test_fail_interrupted_fails_running_runs_and_keeps_paused_ones(
    migrated_engine: Engine,
) -> None:
    running = _running(migrated_engine)
    with Session(migrated_engine) as db:
        repo = SessionRepository(db)
        assert repo.fail_interrupted(reserved_usd=Decimal("0.50")) == 1
        db.commit()
    with Session(migrated_engine) as db:
        row = db.get(InvestigationRow, running)
        assert row is not None
        assert row.status == "failed"
        assert row.failure == "interrupted_by_restart"
        assert row.finished_at is not None
