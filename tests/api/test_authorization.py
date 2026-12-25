"""Who may call what: every route needs a configured key, and sessions stay apart.

Keys are the only identity the API has. Any configured key may read any investigation,
so the isolation checked here is between sessions: closing one session purges only its
own investigations, and a closed session takes no new questions.
"""

import re
from collections.abc import Callable, Iterator
from uuid import UUID, uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from substantiate.api.app import create_app
from substantiate.api.investigations import SESSION_HEADER
from substantiate.orchestration.run import InvestigationResult
from substantiate.storage.orm import InvestigationRow

KEY = "k-auth-current-0123456789abcdef"
WRONG = "k-auth-not-a-key-0123456789abcdef"
EXPECTED_GUARDED_ROUTES = 8


def _runner(
    _investigation: UUID,
    _session: UUID,
    _query: str,
    _on_stage: Callable[[str], None],
    _source: str = "all",
) -> InvestigationResult:
    # Never reached by these tests: the ask is refused before a run starts.
    raise AssertionError("no run should start")


def _app(engine: Engine) -> FastAPI:
    return create_app(engine, api_keys=frozenset({KEY}), runner=_runner)


def _guarded(app: FastAPI) -> Iterator[tuple[str, str]]:
    """(method, path) of every route in the OpenAPI schema, except health."""
    for path, operations in app.openapi()["paths"].items():
        if path == "/v1/health":
            continue
        for method in operations:
            yield method.upper(), path


def _concrete(path: str) -> str:
    return re.sub(r"\{[^}]+\}", lambda _match: str(uuid4()), path)


def test_every_route_but_health_rejects_missing_and_wrong_keys(
    migrated_engine: Engine,
) -> None:
    app = _app(migrated_engine)
    routes = list(_guarded(app))
    # Guards against the route scan finding nothing and passing trivially.
    assert len(routes) >= EXPECTED_GUARDED_ROUTES

    with TestClient(app) as client:
        for method, path in routes:
            for headers in ({}, {"X-API-Key": WRONG}):
                response = client.request(method, _concrete(path), headers=headers)
                # 429 means the guard itself refused after repeated failed keys
                # (see AUTH_FAILURES_PER_MINUTE); it is still a guard refusal.
                assert response.status_code in (401, 429), (method, path, headers)


def test_valid_key_passes_the_guard(migrated_engine: Engine) -> None:
    with TestClient(_app(migrated_engine)) as client:
        response = client.post("/v1/sessions", headers={"X-API-Key": KEY})
    assert response.status_code == 201


def test_ask_in_an_unknown_session_is_404(migrated_engine: Engine) -> None:
    with TestClient(_app(migrated_engine)) as client:
        response = client.post(
            f"/v1/sessions/{uuid4()}/ask",
            json={"query": "does tool X support JSON?"},
            headers={"X-API-Key": KEY},
        )
    assert response.status_code == 404


def test_session_id_must_be_a_uuid(migrated_engine: Engine) -> None:
    with TestClient(_app(migrated_engine)) as client:
        response = client.post(
            "/v1/sessions/not-a-uuid/ask",
            json={"query": "does tool X support JSON?"},
            headers={"X-API-Key": KEY},
        )
    assert response.status_code == 422


def test_closed_session_takes_no_new_question(migrated_engine: Engine) -> None:
    headers = {"X-API-Key": KEY}
    with TestClient(_app(migrated_engine)) as client:
        session = client.post("/v1/sessions", headers=headers).json()["id"]
        assert client.delete(
            f"/v1/sessions/{session}", headers=headers
        ).status_code == (200)
        response = client.post(
            f"/v1/sessions/{session}/ask",
            json={"query": "does tool X support JSON?"},
            headers=headers,
        )
    assert response.status_code == 409


def test_closing_another_session_leaves_this_sessions_record(
    migrated_engine: Engine, seeded: dict[str, UUID]
) -> None:
    headers = {"X-API-Key": KEY}
    with TestClient(_app(migrated_engine)) as client:
        other = client.post("/v1/sessions", headers=headers).json()["id"]
        closed = client.delete(f"/v1/sessions/{other}", headers=headers).json()
        assert closed["purged_investigations"] == 0

        investigation = f"/v1/investigations/{seeded['investigation']}"
        owner = {**headers, SESSION_HEADER: str(seeded["session"])}
        assert client.get(investigation, headers=owner).status_code == 200
        claims = client.get(f"{investigation}/claims", headers=owner)
        assert claims.status_code == 200
        assert claims.json()


def test_closing_a_session_purges_its_own_investigation(
    migrated_engine: Engine, seeded: dict[str, UUID]
) -> None:
    headers = {"X-API-Key": KEY}
    with Session(migrated_engine) as db:
        row = db.get(InvestigationRow, seeded["investigation"])
        assert row is not None
        row.status = "answered"
        db.commit()
    with TestClient(_app(migrated_engine)) as client:
        closed = client.delete(f"/v1/sessions/{seeded['session']}", headers=headers)
        assert closed.json()["purged_investigations"] == 1
        gone = client.get(
            f"/v1/investigations/{seeded['investigation']}",
            headers={**headers, SESSION_HEADER: str(seeded["session"])},
        )
    assert gone.status_code == 404


def test_investigation_read_under_another_sessions_header_is_404(
    migrated_engine: Engine, seeded: dict[str, UUID]
) -> None:
    headers = {"X-API-Key": KEY, SESSION_HEADER: str(uuid4())}
    with TestClient(_app(migrated_engine)) as client:
        response = client.get(
            f"/v1/investigations/{seeded['investigation']}", headers=headers
        )

    assert response.status_code == 404
