"""Postgres job queue for investigation runs (ADR 0024).

Claims use `FOR UPDATE SKIP LOCKED`, so two workers never take the same job. A claim
gives a lease with a fresh token. Renew and finish check that token (fencing): a
worker whose lease was reclaimed cannot change the job.

Every function takes the clock as `now`, so tests drive time. The caller owns the
transaction and commits.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Literal
from uuid import UUID, uuid4

from sqlalchemy import and_, or_, select, update
from sqlalchemy.orm import Session

from substantiate.storage.orm import JobRow

QUEUED = "queued"
RUNNING = "running"
DONE = "done"
FAILED = "failed"


@dataclass(frozen=True)
class Lease:
    job_id: UUID
    investigation_id: UUID
    token: UUID
    attempts: int
    source: str


def enqueue(db: Session, investigation_id: UUID, source: str, now: datetime) -> UUID:
    """Add a queued job for an investigation. Returns the job id."""
    job_id = uuid4()
    db.add(
        JobRow(
            id=job_id,
            investigation_id=investigation_id,
            state=QUEUED,
            source=source,
            attempts=0,
            created_at=now,
            updated_at=now,
        )
    )
    return job_id


def claim(db: Session, worker: str, now: datetime, lease_seconds: int) -> Lease | None:
    """Take the oldest queued job, or a running job whose lease has expired.

    Returns None when no job is available. Skips rows another transaction has
    locked, so concurrent workers each get a different job.
    """
    claimable = select(JobRow.id).where(
        or_(JobRow.not_before.is_(None), JobRow.not_before <= now),
        or_(
            JobRow.state == QUEUED,
            and_(JobRow.state == RUNNING, JobRow.lease_expires_at < now),
        ),
    )
    next_job = (
        claimable.order_by(JobRow.created_at)
        .limit(1)
        .with_for_update(skip_locked=True)
        .scalar_subquery()
    )
    token = uuid4()
    row = db.execute(
        update(JobRow)
        .where(JobRow.id == next_job)
        .values(
            state=RUNNING,
            attempts=JobRow.attempts + 1,
            lease_owner=worker,
            lease_token=token,
            lease_expires_at=now + timedelta(seconds=lease_seconds),
            updated_at=now,
        )
        .returning(JobRow.id, JobRow.investigation_id, JobRow.attempts, JobRow.source)
        .execution_options(synchronize_session=False)
    ).one_or_none()
    if row is None:
        return None
    return Lease(
        job_id=row.id,
        investigation_id=row.investigation_id,
        token=token,
        attempts=row.attempts,
        source=row.source,
    )


def renew(db: Session, lease: Lease, now: datetime, lease_seconds: int) -> bool:
    """Extend the lease. False if the token no longer owns the job."""
    renewed = db.execute(
        update(JobRow)
        .where(
            JobRow.id == lease.job_id,
            JobRow.lease_token == lease.token,
            JobRow.state == RUNNING,
        )
        .values(
            lease_expires_at=now + timedelta(seconds=lease_seconds),
            updated_at=now,
        )
        .returning(JobRow.id)
        .execution_options(synchronize_session=False)
    ).first()
    return renewed is not None


def retry(
    db: Session,
    lease: Lease,
    now: datetime,
    *,
    error: str,
    not_before: datetime,
) -> bool:
    """Requeue the job to run again no earlier than `not_before`. False if the
    token is stale: a stale worker cannot requeue a job another worker owns."""
    requeued = db.execute(
        update(JobRow)
        .where(
            JobRow.id == lease.job_id,
            JobRow.lease_token == lease.token,
            JobRow.state == RUNNING,
        )
        .values(
            state=QUEUED,
            lease_owner=None,
            lease_token=None,
            lease_expires_at=None,
            not_before=not_before,
            last_error=error,
            updated_at=now,
        )
        .returning(JobRow.id)
        .execution_options(synchronize_session=False)
    ).first()
    return requeued is not None


def finish(
    db: Session,
    lease: Lease,
    outcome: Literal["done", "failed"],
    now: datetime,
    error: str | None = None,
) -> bool:
    """Mark the job done or failed and release the lease. False if the token is stale.

    A stale worker's finish is refused, so it cannot overwrite the attempt that
    reclaimed the job.
    """
    state = DONE if outcome == "done" else FAILED
    finished = db.execute(
        update(JobRow)
        .where(
            JobRow.id == lease.job_id,
            JobRow.lease_token == lease.token,
            JobRow.state == RUNNING,
        )
        .values(
            state=state,
            lease_owner=None,
            lease_token=None,
            lease_expires_at=None,
            last_error=error,
            updated_at=now,
        )
        .returning(JobRow.id)
        .execution_options(synchronize_session=False)
    ).first()
    return finished is not None
