from decimal import Decimal

import pytest
from sqlalchemy import Engine

from substantiate.domain.budget import Usage
from substantiate.domain.enums import AnswerStatus
from substantiate.evaluation.load import _percentile, main, run_load
from substantiate.orchestration.run import InvestigationResult
from substantiate.settings import Settings


def _settings(url: str) -> Settings:
    return Settings(
        _env_file=None,
        database_url=url,
        run_mode="queue",
        worker_lease_seconds=2,
        worker_heartbeat_seconds=1,
        worker_poll_seconds=0.05,
    )


def _fake_run(investigation_id, session_id, query, on_stage, source="all", **_options):  # type: ignore[no-untyped-def]
    on_stage({"event": "end", "node": "answer", "agent": "x", "claim": None})
    return InvestigationResult(
        answer="ok",
        answer_status=AnswerStatus.LIMITED,
        claims=(),
        gaps=(),
        trace=(),
        spent=Usage(cost_usd=Decimal("0.01"), calls=1),
    )


def test_load_drains_queue_and_reclaims_killed_jobs(
    migrated_engine: Engine, test_url: str
) -> None:
    report = run_load(
        engine=migrated_engine,
        run=_fake_run,
        settings=_settings(test_url),
        concurrency=3,
        jobs_count=6,
        kills=2,
        timeout_seconds=60,
    )

    assert report.kills == 2
    assert report.done == 6
    assert report.failed == 0
    assert report.lost == 0
    assert report.double_runs == 0  # a killed job runs twice; nothing else does
    assert report.queue_wait_p95_s is not None
    assert report.latency_p95_s is not None


def test_percentile_is_nearest_rank() -> None:
    assert _percentile([1.0, 2.0, 3.0, 4.0], 0.50) == 2.0
    assert _percentile([1.0, 2.0, 3.0, 4.0], 0.95) == 4.0
    assert _percentile([], 0.95) is None


def test_cli_refuses_paid_run_without_yes(
    monkeypatch: pytest.MonkeyPatch, test_url: str
) -> None:
    monkeypatch.setenv("RUN_MODE", "queue")
    monkeypatch.setenv("DATABASE_URL", test_url)

    assert main(["--concurrency", "2"]) == 2
