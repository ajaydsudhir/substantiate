import threading
from datetime import UTC, datetime
from decimal import Decimal
from uuid import uuid4

from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session

from substantiate.api.service import (
    ADMISSION_LOCK_KEY,
    DailyCapReached,
    InvestigationService,
)
from substantiate.orchestration.run import InvestigationResult
from substantiate.storage.session_repository import SessionRepository

T0 = datetime(2026, 12, 31, 12, 0, tzinfo=UTC)


def _no_run(*_args: object, **_kwargs: object) -> InvestigationResult:
    raise AssertionError("admission must not start a run here")


def _service(engine: Engine) -> InvestigationService:
    # Each service has its own in-process lock, as two API processes would.
    return InvestigationService(
        engine,
        _no_run,
        run_cap_usd=Decimal("0.10"),
        daily_cap_usd=Decimal("0.15"),
        admission=threading.Lock(),
    )


def test_admission_waits_for_the_day_lock_held_by_another_process(
    migrated_engine: Engine,
) -> None:
    session_id = uuid4()
    with Session(migrated_engine) as db:
        SessionRepository(db).open_session(session_id, T0)
        db.commit()

    first = _service(migrated_engine)
    second = _service(migrated_engine)
    # One run is open and committed. Another run would take the day past its cap.
    first.accept(session_id, "What is the operating margin?", T0)

    # Another process holds the day's admission lock while it decides.
    holder = Session(migrated_engine)
    holder.execute(select(func.pg_advisory_xact_lock(ADMISSION_LOCK_KEY)))
    outcome: dict[str, BaseException] = {}

    def attempt() -> None:
        try:
            second.accept(session_id, "A second question?", T0)
        except DailyCapReached as error:
            outcome["refused"] = error

    worker = threading.Thread(target=attempt)
    worker.start()
    worker.join(timeout=0.5)
    try:
        # Blocked: it cannot read the open run until the other process decides.
        assert worker.is_alive()
    finally:
        holder.commit()
        holder.close()
    worker.join(timeout=10)

    assert not worker.is_alive()
    assert isinstance(outcome.get("refused"), DailyCapReached)
    # Only the first question was admitted.
    with Session(migrated_engine) as db:
        open_runs = SessionRepository(db).day_commitment(T0)[1]
    assert open_runs == 1
