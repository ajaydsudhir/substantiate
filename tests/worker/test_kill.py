"""Offline worker-kill test (task 7.7, ADR 0024 gate 4).

Real worker processes are killed with SIGKILL while they run queued investigations.
Fake paid providers stand in for models, so the test costs nothing.
"""

import random
import signal
import subprocess
import sys
import time
from collections import Counter
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session

from substantiate.domain.investigation import Investigation
from substantiate.storage import jobs
from substantiate.storage.orm import InvestigationRow, JobRow
from substantiate.storage.session_repository import SessionRepository

CHILD = Path(__file__).with_name("kill_child.py")
T0 = datetime(2026, 12, 31, 12, 0, tzinfo=UTC)
JOBS = 5
KILLS = 50
NODES = "n1,n2,n3,n4,n5"
PAID_COST = Decimal("0.01")
TERMINAL = (jobs.DONE, jobs.FAILED)


def _queue(engine: Engine, count: int) -> list[UUID]:
    ids: list[UUID] = []
    with Session(engine) as db:
        repo = SessionRepository(db)
        for _ in range(count):
            session_id = uuid4()
            repo.open_session(session_id, T0)
            investigation_id = uuid4()
            repo.add_investigation(
                Investigation(
                    id=investigation_id,
                    session_id=session_id,
                    query="q",
                    created_at=T0,
                )
            )
            jobs.enqueue(db, investigation_id, "all", T0)
            ids.append(investigation_id)
        db.commit()
    return ids


def _spawn(url: str, paid_log: Path) -> subprocess.Popen[bytes]:
    return subprocess.Popen(
        [sys.executable, str(CHILD), url, str(paid_log)],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )


def _count_jobs(engine: Engine, states: list[str]) -> int:
    with Session(engine) as db:
        return (
            db.scalar(
                select(func.count()).select_from(JobRow).where(JobRow.state.in_(states))
            )
            or 0
        )


@pytest.mark.slow
def test_fifty_kills_lose_no_job_repeat_no_node_and_no_spend_goes_unrecorded(
    migrated_engine: Engine, test_url: str, tmp_path: Path
) -> None:
    ids = _queue(migrated_engine, JOBS)
    paid_log = tmp_path / "paid.log"
    rng = random.Random(7)  # fixed seed: the same kill schedule on every run
    kills = 0
    in_flight = 0  # kills that landed while a job was running, not in startup
    children: list[subprocess.Popen[bytes]] = []
    try:
        while kills < KILLS and _count_jobs(
            migrated_engine, [jobs.QUEUED, jobs.RUNNING]
        ):
            child = _spawn(test_url, paid_log)
            children.append(child)
            deadline = time.monotonic() + 15
            while (
                child.poll() is None
                and _count_jobs(migrated_engine, [jobs.RUNNING]) == 0
                and time.monotonic() < deadline
            ):
                time.sleep(0.02)
            time.sleep(rng.uniform(0.0, 0.4))
            if child.poll() is not None:
                continue
            if _count_jobs(migrated_engine, [jobs.RUNNING]):
                in_flight += 1
            child.send_signal(signal.SIGKILL)
            child.wait()
            kills += 1
        drain = _spawn(test_url, paid_log)
        children.append(drain)
        _, err = drain.communicate(timeout=300)
        assert drain.returncode == 0, err.decode()
    finally:
        for child in children:
            if child.poll() is None:
                child.kill()

    print(f"kills={kills} in_flight={in_flight}")
    assert kills == KILLS
    assert in_flight >= KILLS // 2, "most kills must land while a job is running"

    # No lost job: every job reached a terminal state, and every run ended answered.
    with Session(migrated_engine) as db:
        states = db.scalars(
            select(JobRow.state).where(JobRow.investigation_id.in_(ids))
        ).all()
        rows = [db.get(InvestigationRow, i) for i in ids]
    assert len(states) == JOBS
    assert all(state in TERMINAL for state in states)
    assert all(row is not None and row.status == "answered" for row in rows)

    # No node result committed twice: each final trail has each node once, and the
    # billed spend is one paid call per node.
    for row in rows:
        assert row is not None
        assert row.answer == NODES
        assert row.spent_usd is not None
        assert row.spent_usd >= PAID_COST * len(NODES.split(","))

    # Spend gate (ADR 0024 gate 4): recorded spend must cover what the provider
    # billed. A call lost in flight is charged a conservative estimate on resume and
    # may be billed again, so repeats are allowed; unrecorded spend is not.
    paid = Counter(line for line in paid_log.read_text().splitlines() if line)
    repaid = sum(count - 1 for count in paid.values())
    for row in rows:
        assert row is not None
        billed = sum(
            count for line, count in paid.items() if line.startswith(f"{row.id}:")
        )
        assert row.spent_usd is not None
        assert row.spent_usd >= PAID_COST * billed, (
            f"unrecorded spend for {row.id}: billed {billed} calls"
        )
    print(f"paid_calls={sum(paid.values())} repaid_after_kill={repaid}")
