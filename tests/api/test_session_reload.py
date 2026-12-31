"""A session reads back after a reload until it is closed or expires (task 11.3).
Needs Postgres."""

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import Engine

from substantiate.api.app import create_app

OPENED = datetime(2026, 12, 31, 9, 0, tzinfo=UTC)
LATER = OPENED + timedelta(minutes=5)


def _app(engine: Engine, clock: datetime) -> FastAPI:
    """A fresh app on the same database: what a reload or a restart looks like."""
    app = create_app(engine=engine)
    app.state.clock = lambda: clock
    return app


@pytest.fixture
def client(migrated_engine: Engine) -> Iterator[TestClient]:
    with TestClient(_app(migrated_engine, OPENED)) as test_client:
        yield test_client


def test_open_session_reads_back_after_a_reload(
    client: TestClient, migrated_engine: Engine
) -> None:
    session_id = client.post("/v1/sessions").json()["id"]

    with TestClient(_app(migrated_engine, LATER)) as reloaded:
        response = reloaded.get(f"/v1/sessions/{session_id}")

    assert response.status_code == 200
    body = response.json()
    assert body["id"] == session_id
    assert body["status"] == "open"
    assert body["closed_at"] is None


def test_reading_restarts_the_expiry_clock(
    client: TestClient, migrated_engine: Engine
) -> None:
    session_id = client.post("/v1/sessions").json()["id"]

    with TestClient(_app(migrated_engine, LATER)) as reloaded:
        response = reloaded.get(f"/v1/sessions/{session_id}")

    assert datetime.fromisoformat(response.json()["last_seen_at"]) == LATER


def test_closed_session_reads_back_as_closed(
    client: TestClient, migrated_engine: Engine
) -> None:
    session_id = client.post("/v1/sessions").json()["id"]
    client.delete(f"/v1/sessions/{session_id}")

    response = client.get(f"/v1/sessions/{session_id}")

    assert response.status_code == 200
    assert response.json()["status"] == "closed"
    assert response.json()["closed_at"] is not None


def test_unknown_session_is_404(client: TestClient) -> None:
    assert client.get(f"/v1/sessions/{uuid4()}").status_code == 404
