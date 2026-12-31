import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from decimal import Decimal
from uuid import uuid4

from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from substantiate.domain.investigation import Investigation
from substantiate.storage.orm import DailySpendRow, InvestigationRow
from substantiate.storage.session_repository import SessionRepository

T0 = datetime(2026, 12, 31, 12, 0, tzinfo=UTC)


def _running(engine: Engine) -> None:
    with Session(engine) as db:
        repo = SessionRepository(db)
        session_id = uuid4()
        repo.open_session(session_id, T0)
        repo.add_investigation(
            Investigation(id=uuid4(), session_id=session_id, query="q", created_at=T0)
        )
        db.commit()


def test_two_finishes_on_the_same_day_both_commit_their_spend(
    migrated_engine: Engine,
) -> None:
    """Two runs end on the same UTC day while the first is still uncommitted. The
    ledger row must be upserted, not inserted twice: a duplicate-key failure rolls
    back the run's settle, and the job is then re-run and paid for again."""
    _running(migrated_engine)
    _running(migrated_engine)
    with Session(migrated_engine) as db:
        investigation_ids = db.scalars(select(InvestigationRow.id)).all()
    first, second = investigation_ids[0], investigation_ids[1]

    first_db = Session(migrated_engine)
    SessionRepository(first_db).cancel(first, Decimal("0.02"))  # not committed yet

    def finish_second() -> None:
        with Session(migrated_engine) as db:
            SessionRepository(db).cancel(second, Decimal("0.03"))
            db.commit()

    with ThreadPoolExecutor(max_workers=1) as pool:
        pending = pool.submit(finish_second)
        time.sleep(0.5)  # let the second insert reach the ledger row and wait on it
        first_db.commit()  # the first ledger insert becomes visible here
        pending.result(timeout=10)  # raises if the second settle failed
    first_db.close()

    with Session(migrated_engine) as db:
        committed = db.scalar(select(DailySpendRow.committed_usd))
    assert committed == Decimal("0.05")
