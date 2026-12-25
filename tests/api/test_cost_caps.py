"""Spending limits at the API: the kill switch and the daily cap."""

from datetime import UTC, datetime
from decimal import Decimal
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from substantiate.api.app import create_app
from substantiate.api.service import DailyCapReached, InvestigationService
from substantiate.orchestration.run import InvestigationResult
from substantiate.storage.session_repository import SessionRepository

RUN_CAP = Decimal("0.50")
SAME_DAY = datetime(2026, 12, 23, 13, 0, tzinfo=UTC)  # seeded rows start at 12:00


def _runner(
    _investigation: object,
    _session: object,
    _query: str,
    _on_stage: object,
    _source: str = "all",
) -> InvestigationResult:
    raise AssertionError("no run should start in these tests")


def test_kill_switch_refuses_every_question(
    migrated_engine: Engine, seeded: dict[str, object]
) -> None:
    app = create_app(
        migrated_engine,
        runner=_runner,  # type: ignore[arg-type]
        kill_switch=True,
    )
    with TestClient(app) as client:
        response = client.post(
            f"/v1/sessions/{seeded['session']}/ask",
            json={"query": "does tool X support JSON?"},
        )
    assert response.status_code == 503
    assert "paused" in response.json()["detail"]


def test_daily_cap_refuses_when_open_runs_would_pass_it(
    migrated_engine: Engine, seeded: dict[str, object]
) -> None:
    # The seeded investigation is open and reserves 0.50. A second run would reserve
    # 0.50 more, which passes a daily cap of 0.90.
    app = create_app(
        migrated_engine,
        runner=_runner,  # type: ignore[arg-type]
        investigation_cost_cap_usd=RUN_CAP,
        daily_cost_cap_usd=Decimal("0.90"),
    )
    app.state.clock = lambda: SAME_DAY
    with TestClient(app) as client:
        response = client.post(
            f"/v1/sessions/{seeded['session']}/ask",
            json={"query": "does tool X support JSON?"},
        )
    assert response.status_code == 429
    assert "daily spending cap" in response.json()["detail"]


def test_service_admits_until_the_day_is_full(migrated_engine: Engine) -> None:
    with Session(migrated_engine) as db:
        sid = uuid4()
        SessionRepository(db).open_session(sid, SAME_DAY)
        db.commit()

    service = InvestigationService(
        migrated_engine,
        lambda *_args: _runner(*_args),  # type: ignore[arg-type,return-value]
        run_cap_usd=RUN_CAP,
        daily_cap_usd=Decimal("1.00"),
    )
    admitted = [service.accept(sid, f"q{i}", SAME_DAY) for i in range(2)]
    assert len(set(admitted)) == 2
    with pytest.raises(DailyCapReached):
        service.accept(sid, "q3", SAME_DAY)


def test_no_daily_cap_configured_admits_without_a_limit(
    migrated_engine: Engine,
) -> None:
    with Session(migrated_engine) as db:
        sid = uuid4()
        SessionRepository(db).open_session(sid, SAME_DAY)
        db.commit()
    service = InvestigationService(
        migrated_engine,
        lambda *_args: _runner(*_args),  # type: ignore[arg-type,return-value]
    )
    for i in range(5):
        service.accept(sid, f"q{i}", SAME_DAY)
