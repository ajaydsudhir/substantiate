from fastapi.testclient import TestClient
from sqlalchemy import Engine

from substantiate.api.app import create_app

KEY = "k-test-current-0123456789"
OTHER = "k-test-rotated-9876543210"
ORIGIN = "https://demo.example.org"


def _client(engine: Engine, **options) -> TestClient:  # type: ignore[no-untyped-def]
    return TestClient(create_app(engine, **options))


def test_health_stays_open_when_keys_are_set(migrated_engine: Engine) -> None:
    with _client(migrated_engine, api_keys=frozenset({KEY})) as client:
        assert client.get("/v1/health").status_code == 200


def test_missing_or_wrong_key_is_401_and_the_key_is_not_echoed(
    migrated_engine: Engine,
) -> None:
    with _client(migrated_engine, api_keys=frozenset({KEY, OTHER})) as client:
        missing = client.post("/v1/sessions")
        wrong = client.post("/v1/sessions", headers={"X-API-Key": "nope"})

    assert missing.status_code == 401
    assert wrong.status_code == 401
    assert "nope" not in wrong.text


def test_any_configured_key_is_accepted(migrated_engine: Engine) -> None:
    with _client(migrated_engine, api_keys=frozenset({KEY, OTHER})) as client:
        first = client.post("/v1/sessions", headers={"X-API-Key": KEY})
        second = client.post("/v1/sessions", headers={"X-API-Key": OTHER})

    assert first.status_code == 201
    assert second.status_code == 201


def test_no_keys_configured_leaves_the_api_open(migrated_engine: Engine) -> None:
    with _client(migrated_engine) as client:
        assert client.post("/v1/sessions").status_code == 201


def test_cors_allows_only_configured_origins(migrated_engine: Engine) -> None:
    options = {
        "Origin": ORIGIN,
        "Access-Control-Request-Method": "POST",
    }
    with _client(migrated_engine, cors_origins=(ORIGIN,)) as client:
        allowed = client.options("/v1/sessions", headers=options)
        denied = client.options(
            "/v1/sessions", headers={**options, "Origin": "https://evil.example"}
        )

    assert allowed.headers.get("access-control-allow-origin") == ORIGIN
    assert "access-control-allow-origin" not in denied.headers


def test_oversized_body_is_413_before_the_route_runs(migrated_engine: Engine) -> None:
    with _client(migrated_engine, max_body_bytes=100) as client:
        response = client.post(
            "/v1/sessions/00000000-0000-0000-0000-000000000000/ask",
            content=b"x" * 500,
            headers={"Content-Type": "application/json"},
        )

    assert response.status_code == 413
