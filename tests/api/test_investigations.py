import threading
from collections.abc import Sequence
from datetime import UTC, datetime
from decimal import Decimal
from time import sleep
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from substantiate.api.app import create_app
from substantiate.api.investigations import SESSION_HEADER
from substantiate.api.service import RunInvestigation
from substantiate.domain.budget import Usage
from substantiate.domain.enums import AnswerStatus
from substantiate.orchestration.run import CancelledRun, InvestigationResult
from substantiate.storage.session_repository import SessionRepository

NOW = datetime(2026, 12, 23, 12, 0, tzinfo=UTC)


def _result(answer: str = "Verified: done.") -> InvestigationResult:
    return InvestigationResult(
        answer=answer,
        answer_status=AnswerStatus.STRONG,
        claims=(),
        gaps=("one gap",),
        trace=(),
        spent=Usage(calls=2, cost_usd=Decimal("0.02")),
    )


def fake_runner(
    investigation_id: UUID,
    session_id: UUID,
    query: str,
    on_stage,
    source: str = "all",
    *,
    cancelled=None,
) -> InvestigationResult:
    on_stage({"event": "end", "node": "interpret", "agent": "x", "claim": None})
    on_stage({"event": "end", "node": "answer", "agent": "x", "claim": None})
    return _result()


def failing_runner(
    investigation_id: UUID,
    session_id: UUID,
    query: str,
    on_stage,
    source: str = "all",
    *,
    cancelled=None,
) -> InvestigationResult:
    raise RuntimeError("provider key sk-secret leaked in message")


@pytest.fixture
def make_client(migrated_engine: Engine):
    clients: list[TestClient] = []

    def make(runner: RunInvestigation) -> TestClient:
        client = TestClient(create_app(engine=migrated_engine, runner=runner))
        client.__enter__()
        clients.append(client)
        return client

    yield make
    for client in clients:
        client.__exit__(None, None, None)


@pytest.fixture
def client(make_client) -> TestClient:
    return make_client(fake_runner)


def _open_session(client: TestClient) -> str:
    return client.post("/v1/sessions").json()["id"]


def _wait_until_finished(
    client: TestClient, session_id: str, investigation_id: str
) -> dict:
    for _ in range(200):
        body = client.get(
            f"/v1/investigations/{investigation_id}",
            headers={SESSION_HEADER: session_id},
        ).json()
        if body["status"] != "running":
            return body
        sleep(0.05)
    raise AssertionError("investigation did not finish")


def test_ask_returns_202_and_the_answer_is_stored(client: TestClient) -> None:
    session_id = _open_session(client)

    response = client.post(
        f"/v1/sessions/{session_id}/ask", json={"query": "does tool X support JSON?"}
    )

    assert response.status_code == 202
    investigation_id = response.json()["investigation_id"]
    body = _wait_until_finished(client, session_id, investigation_id)
    assert body["status"] == "answered"
    assert body["answer"] == "Verified: done."
    assert body["answer_status"] == "strong"
    assert body["stage"] == "answer"
    assert body["steps"] == 2
    assert body["gaps"] == ["one gap"]
    assert Decimal(body["spent_usd"]) == Decimal("0.02")


def test_failed_run_records_only_the_error_name(make_client) -> None:
    client = make_client(failing_runner)
    session_id = _open_session(client)
    investigation_id = client.post(
        f"/v1/sessions/{session_id}/ask", json={"query": "q"}
    ).json()["investigation_id"]

    body = _wait_until_finished(client, session_id, investigation_id)

    assert body["status"] == "failed"
    assert body["failure"] == "RuntimeError"
    assert "sk-secret" not in str(body)


def test_closed_session_refuses_new_questions(client: TestClient) -> None:
    session_id = _open_session(client)
    client.delete(f"/v1/sessions/{session_id}")

    response = client.post(f"/v1/sessions/{session_id}/ask", json={"query": "q"})

    assert response.status_code == 409


def test_unknown_session_is_404(client: TestClient) -> None:
    response = client.post(f"/v1/sessions/{uuid4()}/ask", json={"query": "q"})

    assert response.status_code == 404


@pytest.mark.parametrize("query", ["", "   ", "x" * 501])
def test_bad_query_is_rejected(client: TestClient, query: str) -> None:
    session_id = _open_session(client)

    response = client.post(f"/v1/sessions/{session_id}/ask", json={"query": query})

    assert response.status_code == 422


def test_unknown_investigation_is_404(client: TestClient) -> None:
    headers = {SESSION_HEADER: str(uuid4())}
    assert (
        client.get(f"/v1/investigations/{uuid4()}", headers=headers).status_code == 404
    )
    assert (
        client.get(f"/v1/investigations/{uuid4()}/events", headers=headers).status_code
        == 404
    )


def test_event_stream_reports_progress_then_done(client: TestClient) -> None:
    session_id = _open_session(client)
    investigation_id = client.post(
        f"/v1/sessions/{session_id}/ask", json={"query": "q"}
    ).json()["investigation_id"]
    _wait_until_finished(client, session_id, investigation_id)

    with client.stream(
        "GET",
        f"/v1/investigations/{investigation_id}/events",
        headers={SESSION_HEADER: session_id},
    ) as r:
        assert r.headers["content-type"].startswith("text/event-stream")
        text = r.read().decode()

    assert "event: progress" in text
    assert "event: done" in text
    assert text.rindex("event: done") > text.index("event: progress")


def test_ask_without_runner_is_503(migrated_engine: Engine) -> None:
    with TestClient(create_app(migrated_engine)) as bare:
        session_id = bare.post("/v1/sessions").json()["id"]
        response = bare.post(f"/v1/sessions/{session_id}/ask", json={"query": "q"})

    assert response.status_code == 503


def test_asking_renews_the_session_clock(migrated_engine: Engine) -> None:
    later = datetime(2026, 12, 24, 9, 0, tzinfo=UTC)
    app = create_app(migrated_engine, runner=fake_runner)
    with TestClient(app) as client:
        session_id = client.post("/v1/sessions").json()["id"]
        app.state.clock = lambda: later
        client.post(f"/v1/sessions/{session_id}/ask", json={"query": "q"})
    with Session(migrated_engine) as db:
        record = SessionRepository(db).get_session(UUID(session_id))
    assert record is not None
    assert record.last_seen_at == later


def test_record_reports_the_configured_cost_cap(migrated_engine: Engine) -> None:
    app = create_app(
        migrated_engine,
        runner=fake_runner,
        investigation_cost_cap_usd=Decimal("0.50"),
    )
    with TestClient(app) as client:
        session_id = client.post("/v1/sessions").json()["id"]
        investigation_id = client.post(
            f"/v1/sessions/{session_id}/ask", json={"query": "q"}
        ).json()["investigation_id"]
        body = _wait_until_finished(client, session_id, investigation_id)

    assert Decimal(body["cost_cap_usd"]) == Decimal("0.50")


def _recording_runner(sources: list[str]):
    def runner(
        investigation_id: UUID,
        session_id: UUID,
        query: str,
        on_stage,
        source: str = "all",
        *,
        cancelled=None,
    ) -> InvestigationResult:
        sources.append(source)
        on_stage({"event": "end", "node": "answer", "agent": "x", "claim": None})
        return _result()

    return runner


def test_ask_defaults_to_all_sources(make_client) -> None:
    sources: list[str] = []
    client = make_client(_recording_runner(sources))
    session_id = _open_session(client)

    client.post(f"/v1/sessions/{session_id}/ask", json={"query": "q"})

    _wait_for_runs(sources, 1)
    assert sources == ["all"]


def test_ask_with_github_source_is_passed_to_the_runner(make_client) -> None:
    sources: list[str] = []
    client = make_client(_recording_runner(sources))
    session_id = _open_session(client)

    response = client.post(
        f"/v1/sessions/{session_id}/ask",
        json={"query": "q", "source": "github"},
    )

    assert response.status_code == 202
    _wait_for_runs(sources, 1)
    assert sources == ["github"]


def test_unknown_source_is_rejected(client: TestClient) -> None:
    session_id = _open_session(client)

    response = client.post(
        f"/v1/sessions/{session_id}/ask", json={"query": "q", "source": "web"}
    )

    assert response.status_code == 422


def _wait_for_runs(sources: Sequence[object], count: int) -> None:
    for _ in range(200):
        if len(sources) >= count:
            return
        sleep(0.05)
    raise AssertionError("runner was not called")


def _low_cost_runner(modes: list[bool]):
    def runner(
        investigation_id: UUID,
        session_id: UUID,
        query: str,
        on_stage,
        source: str = "all",
        *,
        low_cost: bool = False,
        cancelled=None,
    ) -> InvestigationResult:
        modes.append(low_cost)
        on_stage({"event": "end", "node": "answer", "agent": "x", "claim": None})
        return _result()

    return runner


def test_ask_with_low_cost_is_passed_to_the_runner(make_client) -> None:
    modes: list[bool] = []
    client = make_client(_low_cost_runner(modes))
    session_id = _open_session(client)

    response = client.post(
        f"/v1/sessions/{session_id}/ask", json={"query": "q", "low_cost": True}
    )

    assert response.status_code == 202
    _wait_for_runs(modes, 1)
    assert modes == [True]


def test_cancel_refused_for_a_finished_run_and_unknown_run_is_404(make_client) -> None:
    client = make_client(fake_runner)
    session_id = _open_session(client)
    investigation_id = client.post(
        f"/v1/sessions/{session_id}/ask", json={"query": "q"}
    ).json()["investigation_id"]
    _wait_until_finished(client, session_id, investigation_id)

    finished = client.post(
        f"/v1/investigations/{investigation_id}/cancel",
        headers={SESSION_HEADER: session_id},
    )
    unknown = client.post(
        f"/v1/investigations/{uuid4()}/cancel",
        headers={SESSION_HEADER: session_id},
    )

    assert finished.status_code == 409
    assert unknown.status_code == 404


def test_cancel_running_run_ends_as_cancelled_and_keeps_its_spend(make_client) -> None:
    started = threading.Event()
    release = threading.Event()

    def gated(
        investigation_id, session_id, query, on_stage, source="all", *, cancelled=None
    ):  # type: ignore[no-untyped-def]
        started.set()
        release.wait(10)
        if cancelled is not None and cancelled():
            return CancelledRun(spent=Usage(cost_usd=Decimal("0.01"), calls=1))
        return _result()

    client = make_client(gated)
    session_id = _open_session(client)
    investigation_id = client.post(
        f"/v1/sessions/{session_id}/ask", json={"query": "q"}
    ).json()["investigation_id"]
    assert started.wait(10)

    response = client.post(
        f"/v1/investigations/{investigation_id}/cancel",
        headers={SESSION_HEADER: session_id},
    )
    release.set()
    body = _wait_until_finished(client, session_id, investigation_id)

    assert response.status_code == 202
    assert response.json()["status"] == "cancel_requested"
    assert body["status"] == "cancelled"
    assert Decimal(body["spent_usd"]) == Decimal("0.01")


def _time_gate_runner(flags: list[int | None]):
    def runner(
        investigation_id: UUID,
        session_id: UUID,
        query: str,
        on_stage,
        source: str = "all",
        *,
        time_gate: bool = False,
        cancelled=None,
    ) -> InvestigationResult:
        flags.append(time_gate)
        on_stage({"event": "end", "node": "answer", "agent": "x", "claim": None})
        return _result()

    return runner


def test_ask_with_time_gate_is_passed_to_the_runner(make_client) -> None:
    flags: list[int | None] = []
    client = make_client(_time_gate_runner(flags))
    session_id = _open_session(client)

    response = client.post(
        f"/v1/sessions/{session_id}/ask", json={"query": "q", "mode": "fast"}
    )

    assert response.status_code == 202
    _wait_for_runs(flags, 1)
    assert flags == [True]


def _activity_runner(flags: list[bool]):
    def runner(
        investigation_id: UUID,
        session_id: UUID,
        query: str,
        on_stage,
        source: str = "all",
        *,
        time_gate: bool = False,
        cancelled=None,
    ) -> InvestigationResult:
        flags.append(time_gate)
        on_stage(
            {"event": "start", "node": "investigate", "agent": "scout", "claim": "C1"}
        )
        on_stage(
            {"event": "end", "node": "investigate", "agent": "scout", "claim": None}
        )
        on_stage({"event": "end", "node": "answer", "agent": "writer", "claim": None})
        return _result()

    return runner


def test_fast_mode_reaches_the_runner_and_live_activity_is_stored(make_client) -> None:
    flags: list[bool] = []
    client = make_client(_activity_runner(flags))
    session_id = _open_session(client)

    response = client.post(
        f"/v1/sessions/{session_id}/ask", json={"query": "q", "mode": "fast"}
    )

    assert response.status_code == 202
    body = _wait_until_finished(client, session_id, response.json()["investigation_id"])
    assert flags == [True]
    assert body["options"]["mode"] == "fast"
    assert [(e["event"], e["node"]) for e in body["activity"]] == [
        ("start", "investigate"),
        ("end", "investigate"),
        ("end", "answer"),
    ]
    assert body["activity"][0]["agent"] == "scout"
    assert body["activity"][0]["claim"] == "C1"
    assert body["activity"][0]["at"]


def test_fast_mode_refuses_review_pauses(make_client) -> None:
    client = make_client(_activity_runner([]))
    session_id = _open_session(client)

    response = client.post(
        f"/v1/sessions/{session_id}/ask",
        json={"query": "q", "mode": "fast", "review": True},
    )

    assert response.status_code == 422
