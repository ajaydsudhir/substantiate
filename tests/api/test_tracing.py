import json
import re
from collections.abc import Iterator
from time import sleep
from uuid import UUID

import pytest
import structlog
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from structlog.contextvars import clear_contextvars

from substantiate.api.app import create_app
from substantiate.api.investigations import SESSION_HEADER
from substantiate.api.tracing import RequestIdMiddleware
from substantiate.logging_setup import configure_logging
from substantiate.orchestration.run import InvestigationResult


@pytest.fixture(autouse=True)
def _reset_logging() -> Iterator[None]:
    configure_logging()
    yield
    clear_contextvars()
    structlog.reset_defaults()


def _log_records(capsys: pytest.CaptureFixture[str]) -> list[dict[str, object]]:
    return [json.loads(line) for line in capsys.readouterr().out.splitlines() if line]


def test_response_echoes_a_valid_incoming_request_id() -> None:
    client = TestClient(create_app())

    response = client.get("/v1/health", headers={"X-Request-ID": "abc-123_X"})

    assert response.headers["X-Request-ID"] == "abc-123_X"


def test_generates_request_id_when_none_sent() -> None:
    client = TestClient(create_app())

    response = client.get("/v1/health")

    assert re.fullmatch(r"[0-9a-f]{32}", response.headers["X-Request-ID"])


@pytest.mark.parametrize("unsafe", ["has space", "x" * 65, "new\nline", "a;b"])
def test_replaces_unsafe_incoming_request_id(unsafe: str) -> None:
    client = TestClient(create_app())

    response = client.get("/v1/health", headers={"X-Request-ID": unsafe})

    assert response.headers["X-Request-ID"] != unsafe
    assert re.fullmatch(r"[0-9a-f]{32}", response.headers["X-Request-ID"])


def test_request_log_line_carries_request_id(
    capsys: pytest.CaptureFixture[str],
) -> None:
    client = TestClient(create_app())

    client.get("/v1/health", headers={"X-Request-ID": "req-42"})

    records = [r for r in _log_records(capsys) if r["event"] == "request handled"]
    assert len(records) == 1
    assert records[0]["request_id"] == "req-42"
    assert records[0]["status"] == 200
    assert records[0]["path"] == "/v1/health"


def test_request_id_does_not_leak_to_the_next_request(
    capsys: pytest.CaptureFixture[str],
) -> None:
    client = TestClient(create_app())
    client.get("/v1/health", headers={"X-Request-ID": "first"})
    capsys.readouterr()

    structlog.get_logger().info("outside")

    (record,) = _log_records(capsys)
    assert "request_id" not in record


def test_middleware_wraps_app_without_engine() -> None:
    app = FastAPI()
    app.add_middleware(RequestIdMiddleware)

    @app.get("/ping")
    def ping() -> dict[str, str]:
        return {"ok": "yes"}

    response = TestClient(app).get("/ping")

    assert response.status_code == 200
    assert "X-Request-ID" in response.headers


def test_worker_log_carries_request_and_investigation_ids(
    migrated_engine: Engine, capsys: pytest.CaptureFixture[str]
) -> None:
    def runner(
        investigation_id: UUID,
        session_id: UUID,
        query: str,
        on_stage: object,
        source: str = "all",
        *,
        cancelled=None,
    ) -> InvestigationResult:
        structlog.get_logger().info("worker step", step="interpret")
        raise RuntimeError("stop after logging")

    with TestClient(create_app(engine=migrated_engine, runner=runner)) as client:
        session_id = client.post("/v1/sessions").json()["id"]
        capsys.readouterr()
        response = client.post(
            f"/v1/sessions/{session_id}/ask",
            json={"query": "does tool X support JSON?"},
            headers={"X-Request-ID": "trace-me-1"},
        )
        investigation_id = response.json()["investigation_id"]
        for _ in range(200):
            status = client.get(
                f"/v1/investigations/{investigation_id}",
                headers={SESSION_HEADER: session_id},
            ).json()
            if status["status"] != "running":
                break
            sleep(0.05)

    records = _log_records(capsys)
    worker = [r for r in records if r["event"] == "worker step"]
    assert len(worker) == 1
    assert worker[0]["request_id"] == "trace-me-1"
    assert worker[0]["investigation_id"] == investigation_id
