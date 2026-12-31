from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from sqlalchemy import Engine, delete, func, select
from sqlalchemy.orm import Session

from substantiate.domain.investigation import Investigation
from substantiate.storage import jobs
from substantiate.storage.orm import InvestigationRow, JobRow
from substantiate.storage.session_repository import SessionRepository

T0 = datetime(2026, 12, 31, 12, 0, tzinfo=UTC)
LEASE = 120


@pytest.fixture
def db(migrated_engine: Engine) -> Iterator[Session]:
    with Session(migrated_engine) as session:
        yield session
        session.rollback()


def _enqueue(db: Session, now: datetime = T0) -> UUID:
    """One session, one investigation, one queued job. Committed, so other
    transactions can see it."""
    repo = SessionRepository(db)
    session_id = uuid4()
    repo.open_session(session_id, now)
    investigation_id = uuid4()
    repo.add_investigation(
        Investigation(
            id=investigation_id,
            session_id=session_id,
            query="What is the operating margin?",
            created_at=now,
        )
    )
    jobs.enqueue(db, investigation_id, "all", now)
    db.commit()
    return investigation_id


def test_claim_takes_queued_job_and_sets_lease(db: Session) -> None:
    investigation_id = _enqueue(db)

    lease = jobs.claim(db, "worker-a", T0, LEASE)
    db.commit()

    assert lease is not None
    assert lease.investigation_id == investigation_id
    assert lease.attempts == 1
    row = db.get(JobRow, lease.job_id)
    assert row is not None
    assert row.state == jobs.RUNNING
    assert row.lease_owner == "worker-a"
    assert row.lease_token == lease.token
    assert row.lease_expires_at == T0 + timedelta(seconds=LEASE)


def test_claim_returns_none_when_no_job(db: Session) -> None:
    assert jobs.claim(db, "worker-a", T0, LEASE) is None


def test_live_lease_is_not_reclaimed(db: Session) -> None:
    _enqueue(db)
    first = jobs.claim(db, "worker-a", T0, LEASE)
    db.commit()

    before_expiry = T0 + timedelta(seconds=LEASE - 1)
    assert jobs.claim(db, "worker-b", before_expiry, LEASE) is None
    assert first is not None


def test_expired_lease_is_reclaimed_and_old_token_is_fenced(db: Session) -> None:
    _enqueue(db)
    old = jobs.claim(db, "worker-a", T0, LEASE)
    db.commit()
    assert old is not None

    after_expiry = T0 + timedelta(seconds=LEASE + 1)
    new = jobs.claim(db, "worker-b", after_expiry, LEASE)
    db.commit()

    assert new is not None
    assert new.job_id == old.job_id
    assert new.token != old.token
    assert new.attempts == 2
    # The stale worker can neither renew nor finish the job.
    assert jobs.renew(db, old, after_expiry, LEASE) is False
    assert jobs.finish(db, old, "done", after_expiry) is False
    # The current worker can.
    assert jobs.renew(db, new, after_expiry, LEASE) is True
    db.commit()


def test_finish_releases_lease_and_marks_done(db: Session) -> None:
    _enqueue(db)
    lease = jobs.claim(db, "worker-a", T0, LEASE)
    db.commit()
    assert lease is not None

    assert jobs.finish(db, lease, "done", T0 + timedelta(seconds=5)) is True
    db.commit()

    row = db.get(JobRow, lease.job_id)
    assert row is not None
    assert row.state == jobs.DONE
    assert row.lease_token is None
    assert row.lease_owner is None
    assert jobs.claim(db, "worker-b", T0 + timedelta(seconds=6), LEASE) is None


def test_failed_finish_keeps_error_type_only(db: Session) -> None:
    _enqueue(db)
    lease = jobs.claim(db, "worker-a", T0, LEASE)
    db.commit()
    assert lease is not None

    jobs.finish(db, lease, "failed", T0, error="MissingKeyError")
    db.commit()

    row = db.get(JobRow, lease.job_id)
    assert row is not None
    assert row.state == jobs.FAILED
    assert row.last_error == "MissingKeyError"


def test_concurrent_claims_take_different_jobs(migrated_engine: Engine) -> None:
    with Session(migrated_engine) as setup:
        _enqueue(setup)
        _enqueue(setup)

    # `first` holds its row lock until it is rolled back. `second` must skip that
    # row (SKIP LOCKED) and take the other job, not wait or pick the same one.
    with Session(migrated_engine) as first, Session(migrated_engine) as second:
        a = jobs.claim(first, "worker-a", T0, LEASE)
        b = jobs.claim(second, "worker-b", T0, LEASE)
        assert a is not None
        assert b is not None
        assert a.job_id != b.job_id
        second.commit()
        first.rollback()


def test_purge_removes_job_with_its_investigation(db: Session) -> None:
    investigation_id = _enqueue(db)
    db.execute(delete(InvestigationRow).where(InvestigationRow.id == investigation_id))
    db.commit()

    remaining = db.scalar(
        select(func.count())
        .select_from(JobRow)
        .where(JobRow.investigation_id == investigation_id)
    )
    assert remaining == 0


def test_retried_job_is_not_claimed_before_not_before(db: Session) -> None:
    investigation_id = _enqueue(db)
    lease = jobs.claim(db, "worker-a", T0, LEASE)
    assert lease is not None
    assert jobs.retry(
        db,
        lease,
        T0,
        error="TransientError",
        not_before=T0 + timedelta(seconds=30),
    )
    db.commit()

    too_early = jobs.claim(db, "worker-b", T0 + timedelta(seconds=29), LEASE)
    db.commit()
    due = jobs.claim(db, "worker-b", T0 + timedelta(seconds=30), LEASE)
    db.commit()

    assert too_early is None
    assert due is not None
    assert due.investigation_id == investigation_id
    assert due.attempts == 2
    row = db.get(JobRow, due.job_id)
    assert row is not None
    assert row.last_error == "TransientError"


def test_stale_token_cannot_requeue_a_job(db: Session) -> None:
    _enqueue(db)
    lease = jobs.claim(db, "worker-a", T0, LEASE)
    assert lease is not None
    stale = jobs.Lease(
        job_id=lease.job_id,
        investigation_id=lease.investigation_id,
        token=uuid4(),
        attempts=lease.attempts,
        source=lease.source,
    )

    assert not jobs.retry(db, stale, T0, error="x", not_before=T0)
    row = db.get(JobRow, lease.job_id)
    assert row is not None
    assert row.state == jobs.RUNNING
