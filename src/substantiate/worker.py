"""Worker process for queued investigations (ADR 0024).

`python -m substantiate.worker` takes one job at a time, runs it with the server keys
and stores the result. While a run is long, a heartbeat thread renews the job's lease.

Every job change is fenced by the lease token. Settling a job updates the job row
first (refused if the token is stale), and stores the result in the same transaction.
So a worker that lost its lease cannot store a result, and a result is never stored
twice.
"""

import os
import signal
import socket
import threading
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

import structlog
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from substantiate.api.composition import build_run_investigation, run_cap_usd
from substantiate.api.service import RunInvestigation, cancel_run, store_result
from substantiate.domain.budget import Usage
from substantiate.llm.keys import MissingKeyError
from substantiate.llm.types import TransientError
from substantiate.logging_setup import bind_log_ids, configure_logging
from substantiate.orchestration.run import CancelledRun, InvestigationResult, PausedRun
from substantiate.settings import Settings
from substantiate.storage import jobs
from substantiate.storage.engine import make_engine
from substantiate.storage.session_repository import SessionRepository

log = structlog.get_logger()

Clock = Callable[[], datetime]


def _utcnow() -> datetime:
    return datetime.now(UTC)


class _Heartbeat:
    """Renews a lease every `every` seconds until stopped. Sets `lost` if the lease
    is no longer ours, so the run can stop early."""

    def __init__(
        self,
        engine: Engine,
        lease: jobs.Lease,
        *,
        every: float,
        lease_seconds: int,
        clock: Clock,
    ) -> None:
        self._engine = engine
        self._lease = lease
        self._every = every
        self._lease_seconds = lease_seconds
        self._clock = clock
        self._stop = threading.Event()
        self.lost = threading.Event()
        self._thread = threading.Thread(target=self._beat, daemon=True)

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._thread.join()

    def _beat(self) -> None:
        while not self._stop.wait(self._every):
            try:
                with Session(self._engine) as db:
                    alive = jobs.renew(
                        db, self._lease, self._clock(), self._lease_seconds
                    )
                    db.commit()
            except Exception:
                # A failed renewal ends the heartbeat; the lease then expires and the
                # job is reclaimed. The fence stops this worker's late writes.
                log.exception("lease renewal failed")
                self.lost.set()
                return
            if not alive:
                self.lost.set()
                return


def _reason(error: BaseException) -> str:
    # Names variables only for a missing key; never a message that could hold a key.
    if isinstance(error, MissingKeyError):
        return str(error)
    return type(error).__name__


def _settle(
    engine: Engine,
    lease: jobs.Lease,
    clock: Clock,
    *,
    result: InvestigationResult | None = None,
    cancelled: CancelledRun | None = None,
    error: str | None = None,
    reserved_usd: Decimal,
) -> bool:
    """Finish the job and store its result in one transaction. Returns False when
    the lease was lost, in which case nothing is stored."""
    outcome = "done" if error is None else "failed"
    with Session(engine) as db:
        if not jobs.finish(db, lease, outcome, clock(), error=error):
            db.rollback()
            log.warning("lease lost before settling; result discarded")
            return False
        repo = SessionRepository(db)
        if result is not None:
            store_result(repo, lease.investigation_id, result)
        elif cancelled is not None:
            cancel_run(repo, lease.investigation_id, cancelled)
        else:
            repo.fail(
                lease.investigation_id,
                error or "UnknownError",
                reserved_usd=reserved_usd,
            )
        db.commit()
    return True


def _cancel_requested(engine: Engine, investigation_id: UUID) -> bool:
    with Session(engine) as db:
        return SessionRepository(db).cancel_requested(investigation_id)


def _retry(
    engine: Engine,
    lease: jobs.Lease,
    clock: Clock,
    *,
    error: str,
    base_seconds: int,
) -> bool:
    """Requeue a job that hit a transient error, after exponential backoff. The
    investigation stays running, so it keeps its session slot. False when the lease
    was lost, in which case nothing is requeued."""
    now = clock()
    delay = base_seconds * 2 ** (lease.attempts - 1)
    with Session(engine) as db:
        if not jobs.retry(
            db, lease, now, error=error, not_before=now + timedelta(seconds=delay)
        ):
            db.rollback()
            log.warning("lease lost before retry; job not requeued")
            return False
        db.commit()
    log.info(
        "investigation retry scheduled", attempt=lease.attempts, delay_seconds=delay
    )
    return True


def process_next(
    engine: Engine,
    run: RunInvestigation,
    settings: Settings,
    worker_id: str,
    *,
    clock: Clock = _utcnow,
) -> bool:
    """Claim and run one job. Returns False when no job was available."""
    with Session(engine) as db:
        lease = jobs.claim(db, worker_id, clock(), settings.worker_lease_seconds)
        db.commit()
    if lease is None:
        return False
    bind_log_ids(investigation_id=str(lease.investigation_id))
    reserved = run_cap_usd(settings, low_cost=False)
    with Session(engine) as db:
        investigation = SessionRepository(db).get_investigation(lease.investigation_id)
    if investigation is None:
        _settle(
            engine,
            lease,
            clock,
            error="InvestigationMissing",
            reserved_usd=reserved,
        )
        return True

    if _cancel_requested(engine, lease.investigation_id):
        # Stopped before any node ran, so no spend to keep.
        _settle(
            engine,
            lease,
            clock,
            cancelled=CancelledRun(spent=Usage()),
            reserved_usd=reserved,
        )
        return True

    heartbeat = _Heartbeat(
        engine,
        lease,
        every=settings.worker_heartbeat_seconds,
        lease_seconds=settings.worker_lease_seconds,
        clock=clock,
    )
    heartbeat.start()
    try:

        def on_stage(event: dict[str, Any]) -> None:
            with Session(engine) as db:
                SessionRepository(db).record_event(
                    lease.investigation_id, event, now=datetime.now(UTC)
                )
                db.commit()

        outcome = run(
            lease.investigation_id,
            investigation.session_id,
            investigation.query,
            on_stage,
            lease.source,
            cancelled=lambda: _cancel_requested(engine, lease.investigation_id),
        )
    except Exception as error:
        reason = _reason(error)
        if isinstance(error, TransientError):
            if lease.attempts < settings.worker_max_attempts:
                # Finished nodes are checkpointed and their paid calls cached, so the
                # next attempt resumes without paying for them again.
                _retry(
                    engine,
                    lease,
                    clock,
                    error=reason,
                    base_seconds=settings.worker_retry_base_seconds,
                )
                return True
            reason = f"{reason} after {lease.attempts} attempts"
        log.warning("investigation failed", reason=reason)
        _settle(engine, lease, clock, error=reason, reserved_usd=reserved)
    else:
        if isinstance(outcome, CancelledRun):
            _settle(engine, lease, clock, cancelled=outcome, reserved_usd=reserved)
        elif isinstance(outcome, PausedRun):
            # Queue mode takes no review options, so a pause is a fault.
            log.warning("unexpected review pause in queued run")
            _settle(
                engine, lease, clock, error="UnexpectedPause", reserved_usd=reserved
            )
        else:
            _settle(engine, lease, clock, result=outcome, reserved_usd=reserved)
    finally:
        heartbeat.stop()
    return True


def run_forever(
    engine: Engine,
    run: RunInvestigation,
    settings: Settings,
    stop: threading.Event,
    *,
    worker_id: str | None = None,
) -> None:
    """Loop until `stop` is set. Finishes the current job before returning."""
    if settings.worker_heartbeat_seconds >= settings.worker_lease_seconds:
        raise ValueError(
            "WORKER_HEARTBEAT_SECONDS must be less than WORKER_LEASE_SECONDS"
        )
    worker = worker_id or f"{socket.gethostname()}:{os.getpid()}:{uuid4().hex[:8]}"
    log.info("worker started", worker=worker)
    while not stop.is_set():
        if not process_next(engine, run, settings, worker):
            stop.wait(settings.worker_poll_seconds)
    log.info("worker stopped", worker=worker)


def main() -> None:
    configure_logging()
    settings = Settings()
    if settings.run_mode != "queue":
        raise SystemExit(
            "RUN_MODE must be 'queue' to start a worker (see .env.example)"
        )
    engine = make_engine(settings.database_url)
    # Durable: every node is checkpointed, so a job resumes after a worker restart.
    run = build_run_investigation(settings, engine, durable=True)
    stop = threading.Event()
    # SIGTERM (a container stop) finishes the current job, then exits.
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    run_forever(engine, run, settings, stop)


if __name__ == "__main__":
    main()
