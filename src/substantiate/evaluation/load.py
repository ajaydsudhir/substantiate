"""Load harness for worker runs (task 7.9). Built here; the R1 run uses it.

It enqueues investigations, runs N worker threads over the Postgres queue, can
simulate worker deaths, and reports queue wait and latency against ADR 0024 (G3).

Latency is measured in this process: enqueue to the run returning, before the
result is stored. It is an upper bound for the queue's share, not a full trace.

Real runs spend money. The CLI refuses to start without `--yes` and prints the
spend bound first.
"""

import argparse
import json
import math
import sys
import threading
import time
from collections import Counter
from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from uuid import UUID, uuid4

from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session

from substantiate.domain.investigation import Investigation
from substantiate.orchestration.run import RunOutcome
from substantiate.settings import Settings
from substantiate.storage import jobs
from substantiate.storage.engine import make_engine
from substantiate.storage.orm import JobRow
from substantiate.storage.session_repository import SessionRepository
from substantiate.worker import process_next

TERMINAL = (jobs.DONE, jobs.FAILED)


class SimulatedKill(BaseException):
    """A worker death. BaseException, so process_next does not settle the job: its
    lease expires and another worker reclaims it, as after a real SIGKILL."""


@dataclass(frozen=True)
class LoadReport:
    concurrency: int
    jobs: int
    kills: int
    done: int
    failed: int
    lost: int
    double_runs: int
    queue_wait_p50_s: float | None
    queue_wait_p95_s: float | None
    latency_p50_s: float | None
    latency_p95_s: float | None
    elapsed_s: float

    def to_json(self) -> str:
        return json.dumps(asdict(self), indent=2)


def _percentile(values: list[float], q: float) -> float | None:
    """Nearest-rank percentile, rounded to milliseconds. None if no values."""
    if not values:
        return None
    ordered = sorted(values)
    rank = math.ceil(q * len(ordered))
    return round(ordered[max(rank, 1) - 1], 3)


def _enqueue(engine: Engine, count: int) -> list[UUID]:
    now = datetime.now(UTC)
    ids: list[UUID] = []
    with Session(engine) as db:
        repo = SessionRepository(db)
        for index in range(count):
            session_id = uuid4()
            repo.open_session(session_id, now)
            investigation_id = uuid4()
            repo.add_investigation(
                Investigation(
                    id=investigation_id,
                    session_id=session_id,
                    query=f"load query {index}",
                    created_at=now,
                )
            )
            jobs.enqueue(db, investigation_id, "all", now)
            ids.append(investigation_id)
        db.commit()
    return ids


def _open_jobs(engine: Engine) -> int:
    with Session(engine) as db:
        return (
            db.scalar(
                select(func.count())
                .select_from(JobRow)
                .where(JobRow.state.in_([jobs.QUEUED, jobs.RUNNING]))
            )
            or 0
        )


def run_load(
    *,
    engine: Engine,
    run: Callable[..., RunOutcome],
    settings: Settings,
    concurrency: int,
    jobs_count: int,
    kills: int = 0,
    timeout_seconds: float = 600,
) -> LoadReport:
    """Enqueue `jobs_count` investigations and drain them with `concurrency` workers.

    The first `kills` investigations are killed once, after their first node. Each
    kill leaves the job to be reclaimed after the lease expires.
    """
    if kills > jobs_count:
        raise ValueError("kills cannot exceed jobs")
    started_at = time.monotonic()
    ids = _enqueue(engine, jobs_count)
    enqueued = {investigation_id: started_at for investigation_id in ids}
    killed = set(ids[:kills])
    starts: Counter[UUID] = Counter()
    first_start: dict[UUID, float] = {}
    finished: dict[UUID, float] = {}
    lock = threading.Lock()
    killed_once: set[UUID] = set()

    def wrapped(investigation_id, session_id, query, on_stage, source="all", **options):  # type: ignore[no-untyped-def]
        with lock:
            starts[investigation_id] += 1
            first_start.setdefault(investigation_id, time.monotonic())
            die = investigation_id in killed and investigation_id not in killed_once
            if die:
                killed_once.add(investigation_id)
        if die:
            on_stage({"event": "end", "node": "load", "agent": None, "claim": None})
            raise SimulatedKill()
        result = run(investigation_id, session_id, query, on_stage, source, **options)
        with lock:
            finished[investigation_id] = time.monotonic()
        return result

    def worker(name: str) -> None:
        while True:
            try:
                ran = process_next(engine, wrapped, settings, name)
            except SimulatedKill:
                continue  # the thread stands in for a restarted worker process
            if ran:
                continue
            if _open_jobs(engine) == 0:
                return
            time.sleep(settings.worker_poll_seconds)

    threads = [
        threading.Thread(target=worker, args=(f"load-{i}",), daemon=True)
        for i in range(concurrency)
    ]
    for thread in threads:
        thread.start()
    deadline = time.monotonic() + timeout_seconds
    for thread in threads:
        thread.join(timeout=max(0.0, deadline - time.monotonic()))

    with Session(engine) as db:
        states = dict(
            db.execute(
                select(JobRow.investigation_id, JobRow.state).where(
                    JobRow.investigation_id.in_(ids)
                )
            ).all()
        )
    done = sum(1 for i in ids if states.get(i) == jobs.DONE)
    failed = sum(1 for i in ids if states.get(i) == jobs.FAILED)
    lost = jobs_count - done - failed
    double_runs = sum(max(0, starts[i] - (2 if i in killed else 1)) for i in ids)
    waits = [first_start[i] - enqueued[i] for i in ids if i in first_start]
    latencies = [finished[i] - enqueued[i] for i in ids if i in finished]
    return LoadReport(
        concurrency=concurrency,
        jobs=jobs_count,
        kills=len(killed),
        done=done,
        failed=failed,
        lost=lost,
        double_runs=double_runs,
        queue_wait_p50_s=_percentile(waits, 0.50),
        queue_wait_p95_s=_percentile(waits, 0.95),
        latency_p50_s=_percentile(latencies, 0.50),
        latency_p95_s=_percentile(latencies, 0.95),
        elapsed_s=round(time.monotonic() - started_at, 3),
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Load harness for worker runs (7.9).")
    parser.add_argument("--concurrency", type=int, default=20)
    parser.add_argument("--jobs", type=int, default=None, help="default: concurrency")
    parser.add_argument(
        "--kill", type=int, default=0, help="investigations to kill once"
    )
    parser.add_argument("--timeout", type=float, default=600)
    parser.add_argument("--yes", action="store_true", help="confirm real paid runs")
    args = parser.parse_args(argv)
    jobs_count = args.jobs if args.jobs is not None else args.concurrency

    settings = Settings()
    if settings.run_mode != "queue":
        print("RUN_MODE must be queue for a load run", file=sys.stderr)
        return 2
    cap = settings.investigation_cost_cap_usd
    print(
        f"This run starts {jobs_count} paid investigations, each capped at {cap} USD "
        f"(bound {jobs_count * cap} USD).",
        file=sys.stderr,
    )
    if not args.yes:
        print("Refusing without --yes.", file=sys.stderr)
        return 2

    from substantiate.api.composition import build_run_investigation

    engine = make_engine(settings.database_url)
    run = build_run_investigation(settings, engine, durable=True)
    report = run_load(
        engine=engine,
        run=run,
        settings=settings,
        concurrency=args.concurrency,
        jobs_count=jobs_count,
        kills=args.kill,
        timeout_seconds=args.timeout,
    )
    print(report.to_json())
    return 0 if report.lost == 0 and report.double_runs == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
