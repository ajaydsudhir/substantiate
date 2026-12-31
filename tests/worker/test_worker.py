import threading
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import UUID, uuid4

import pytest
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from substantiate.api.service import InvestigationService
from substantiate.domain.budget import Usage
from substantiate.domain.enums import AnswerStatus
from substantiate.domain.investigation import Investigation
from substantiate.llm.types import TransientError
from substantiate.orchestration.run import CancelledRun, InvestigationResult
from substantiate.settings import Settings
from substantiate.storage import jobs
from substantiate.storage.engine import make_engine
from substantiate.storage.orm import InvestigationRow, JobRow
from substantiate.storage.session_repository import SessionRepository
from substantiate.worker import process_next, run_forever

T0 = datetime(2026, 12, 31, 12, 0, tzinfo=UTC)
LEASE = 120


def _settings(url: str) -> Settings:
    return Settings(
        _env_file=None,
        database_url=url,
        run_mode="queue",
        worker_lease_seconds=LEASE,
        worker_heartbeat_seconds=30,
        worker_poll_seconds=0.01,
    )


def _queued(engine: Engine, query: str = "What is the operating margin?") -> UUID:
    """One session, one queued investigation, committed."""
    with Session(engine) as db:
        repo = SessionRepository(db)
        session_id = uuid4()
        repo.open_session(session_id, T0)
        investigation_id = uuid4()
        repo.add_investigation(
            Investigation(
                id=investigation_id,
                session_id=session_id,
                query=query,
                created_at=T0,
            )
        )
        jobs.enqueue(db, investigation_id, "all", T0)
        db.commit()
    return investigation_id


def _investigation(engine: Engine, investigation_id: UUID) -> InvestigationRow:
    with Session(engine) as db:
        row = db.get(InvestigationRow, investigation_id)
        assert row is not None
        db.expunge(row)
        return row


def _job(engine: Engine, investigation_id: UUID) -> JobRow:
    with Session(engine) as db:
        row = db.scalar(
            select(JobRow).where(JobRow.investigation_id == investigation_id)
        )
        assert row is not None
        db.expunge(row)
        return row


def _result(answer: str) -> InvestigationResult:
    return InvestigationResult(
        answer=answer,
        answer_status=AnswerStatus.LIMITED,
        claims=(),
        gaps=(),
        trace=(),
        spent=Usage(cost_usd=Decimal("0.01"), calls=1),
    )


def test_no_job_returns_false(migrated_engine: Engine, test_url: str) -> None:
    def run(*_args: object, **_kwargs: object) -> InvestigationResult:
        raise AssertionError("no job, so no run")

    assert (
        process_next(migrated_engine, run, _settings(test_url), "w1", clock=lambda: T0)
        is False
    )


def test_cancel_requested_before_claim_runs_nothing_and_keeps_no_spend(
    migrated_engine: Engine, test_url: str
) -> None:
    investigation_id = _queued(migrated_engine)
    with Session(migrated_engine) as db:
        assert SessionRepository(db).request_cancel(investigation_id)
        db.commit()
    calls: list[str] = []

    def run(inv_id, session_id, query, on_stage, source, **_options):  # type: ignore[no-untyped-def]
        calls.append("ran")
        return _result("never")

    ran = process_next(
        migrated_engine, run, _settings(test_url), "w1", clock=lambda: T0
    )

    assert ran is True
    assert calls == []
    assert _job(migrated_engine, investigation_id).state == jobs.DONE
    row = _investigation(migrated_engine, investigation_id)
    assert row.status == "cancelled"
    assert row.spent_usd == Decimal(0)


def test_cancelled_run_keeps_spend_of_finished_nodes(
    migrated_engine: Engine, test_url: str
) -> None:
    investigation_id = _queued(migrated_engine)

    def run(inv_id, session_id, query, on_stage, source, **_options):  # type: ignore[no-untyped-def]
        return CancelledRun(spent=Usage(cost_usd=Decimal("0.02"), calls=2))

    process_next(migrated_engine, run, _settings(test_url), "w1", clock=lambda: T0)

    assert _job(migrated_engine, investigation_id).state == jobs.DONE
    row = _investigation(migrated_engine, investigation_id)
    assert row.status == "cancelled"
    assert row.spent_usd == Decimal("0.02")
    assert row.answer is None


def test_successful_run_stores_result_and_marks_job_done(
    migrated_engine: Engine, test_url: str
) -> None:
    investigation_id = _queued(migrated_engine)
    seen: dict[str, object] = {}

    def run(inv_id, session_id, query, on_stage, source, **_options):  # type: ignore[no-untyped-def]
        seen.update(inv_id=inv_id, query=query, source=source)
        return _result("Operating margin was 14 percent.")

    ran = process_next(
        migrated_engine, run, _settings(test_url), "w1", clock=lambda: T0
    )

    assert ran is True
    assert seen["inv_id"] == investigation_id
    assert seen["query"] == "What is the operating margin?"
    assert seen["source"] == "all"
    assert _job(migrated_engine, investigation_id).state == jobs.DONE
    assert _investigation(migrated_engine, investigation_id).answer == (
        "Operating margin was 14 percent."
    )


def test_failed_run_marks_job_and_investigation_failed(
    migrated_engine: Engine, test_url: str
) -> None:
    investigation_id = _queued(migrated_engine)

    def run(*_args: object, **_kwargs: object) -> InvestigationResult:
        raise RuntimeError("provider timed out with a message that must not be stored")

    process_next(migrated_engine, run, _settings(test_url), "w1", clock=lambda: T0)

    job = _job(migrated_engine, investigation_id)
    assert job.state == jobs.FAILED
    assert job.last_error == "RuntimeError"
    stored = _investigation(migrated_engine, investigation_id)
    assert stored.failure == "RuntimeError"
    assert stored.answer is None


def test_stale_worker_stores_nothing_after_lease_is_reclaimed(
    migrated_engine: Engine, test_url: str
) -> None:
    """A worker whose lease expired must not store its result. Another worker has
    taken the job, so the stale result is discarded and the job stays with the new
    holder."""
    investigation_id = _queued(migrated_engine)
    later = T0 + timedelta(seconds=LEASE + 1)

    def run(*_args: object, **_kwargs: object) -> InvestigationResult:
        # While this worker is slow, its lease expires and worker w2 claims the job.
        with Session(migrated_engine) as db:
            reclaimed = jobs.claim(db, "w2", later, LEASE)
            db.commit()
        assert reclaimed is not None
        return _result("stale answer")

    process_next(migrated_engine, run, _settings(test_url), "w1", clock=lambda: T0)

    job = _job(migrated_engine, investigation_id)
    assert job.state == jobs.RUNNING
    assert job.lease_owner == "w2"
    stored = _investigation(migrated_engine, investigation_id)
    assert stored.answer is None
    assert stored.status == "running"


def test_queue_mode_launch_enqueues_without_running(
    migrated_engine: Engine, test_url: str
) -> None:
    with Session(migrated_engine) as db:
        repo = SessionRepository(db)
        session_id = uuid4()
        repo.open_session(session_id, T0)
        db.commit()

    def run(*_args: object, **_kwargs: object) -> InvestigationResult:
        raise AssertionError("queue mode must not run in the API process")

    service = InvestigationService(
        migrated_engine, run, queue_mode=True, admission=threading.Lock()
    )
    investigation_id = service.accept(session_id, "What is the operating margin?", T0)
    service.launch(investigation_id, session_id, "What is the operating margin?", "all")

    job = _job(migrated_engine, investigation_id)
    assert job.state == jobs.QUEUED
    assert job.source == "all"


def test_worker_refuses_to_start_with_heartbeat_not_below_lease(test_url: str) -> None:
    # make_engine opens no connection, so no database is needed for this check.
    engine = make_engine(test_url)
    settings = _settings(test_url).model_copy(update={"worker_heartbeat_seconds": 120})

    def run(*_args: object, **_kwargs: object) -> InvestigationResult:
        raise AssertionError("never reached")

    with pytest.raises(ValueError):
        run_forever(engine, run, settings, threading.Event())


def test_transient_errors_back_off_then_dead_letter_after_three_attempts(
    migrated_engine: Engine, test_url: str
) -> None:
    """Attempts run at T0, T0+30 s and T0+90 s (30 s, then 60 s back-off). The third
    transient failure dead-letters the job; the investigation is marked failed."""
    investigation_id = _queued(migrated_engine)
    now = [T0]
    runs: list[datetime] = []

    def run(inv_id, session_id, query, on_stage, source, **_options):  # type: ignore[no-untyped-def]
        runs.append(now[0])
        raise TransientError("provider busy")

    settings = _settings(test_url)

    def tick(at: datetime) -> bool:
        now[0] = at
        return process_next(migrated_engine, run, settings, "w1", clock=lambda: now[0])

    assert tick(T0) is True
    job = _job(migrated_engine, investigation_id)
    assert job.state == jobs.QUEUED
    assert job.not_before == T0 + timedelta(seconds=30)
    assert _investigation(migrated_engine, investigation_id).status == "running"

    assert tick(T0 + timedelta(seconds=29)) is False  # not due yet
    assert tick(T0 + timedelta(seconds=30)) is True
    assert _job(migrated_engine, investigation_id).not_before == T0 + timedelta(
        seconds=90
    )

    assert tick(T0 + timedelta(seconds=90)) is True
    job = _job(migrated_engine, investigation_id)
    assert job.state == jobs.FAILED  # dead-lettered
    assert job.attempts == 3
    row = _investigation(migrated_engine, investigation_id)
    assert row.status == "failed"
    assert row.failure == "TransientError after 3 attempts"
    assert runs == [T0, T0 + timedelta(seconds=30), T0 + timedelta(seconds=90)]
