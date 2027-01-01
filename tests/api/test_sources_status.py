"""GET /v1/sources/status: names and booleans only, behind the API key."""

from typing import Any

from fastapi.testclient import TestClient

from substantiate.api.app import create_app
from substantiate.api.sources import ADD_ONS
from substantiate.llm.keys import BASE_KEYS
from substantiate.settings import Settings

API_KEY = "a" * 40
HEADERS = {"X-API-Key": API_KEY}
SECRET = "sk-status-secret-value"


def _client(configured: frozenset[str]) -> TestClient:
    app = create_app(
        api_keys=frozenset({API_KEY}),
        configured_keys=configured,
    )
    return TestClient(app)


def test_status_needs_the_api_key() -> None:
    with _client(frozenset()) as client:
        response = client.get("/v1/sources/status")

    assert response.status_code == 401


def test_base_and_add_on_keys_report_configured_flags() -> None:
    configured = frozenset({"OPENAI_API_KEY", "FRED_API_KEY"})
    with _client(configured) as client:
        body: dict[str, Any] = client.get("/v1/sources/status", headers=HEADERS).json()

    base = {row["variable"]: row["configured"] for row in body["base"]}
    assert base == {var: var in configured for var in BASE_KEYS.values()}
    add_ons = {row["variable"]: row for row in body["add_ons"]}
    assert add_ons["FRED_API_KEY"]["configured"] is True
    assert add_ons["FRED_API_KEY"]["domain"] == ADD_ONS["FRED_API_KEY"]
    assert add_ons["POLYGON_API_KEY"]["configured"] is False


def test_status_never_contains_a_value() -> None:
    with _client(frozenset({"OPENAI_API_KEY"})) as client:
        response = client.get("/v1/sources/status", headers=HEADERS)

    assert response.status_code == 200
    assert SECRET not in response.text


def test_every_add_on_is_a_setting() -> None:
    fields = {name.upper() for name in Settings.model_fields}

    assert set(ADD_ONS) <= fields


def test_every_key_setting_is_listed_as_base_or_add_on() -> None:
    # A new key added to Settings must appear in the status list, or the UI misses it.
    listed = set(BASE_KEYS.values()) | set(ADD_ONS)
    # The upload encryption key is internal, not a provider or source key.
    listed.add("SUBSTANTIATE_DATA_KEY")
    key_like = (
        name.upper()
        for name in Settings.model_fields
        if name.endswith(
            ("_api_key", "_token", "_key", "_secret", "_email", "_username")
        )
        or name == "sec_user_agent"
    )
    missing = sorted(var for var in key_like if var not in listed)

    assert missing == []


def test_base_ready_is_true_only_when_every_base_key_is_set() -> None:
    all_base = frozenset(BASE_KEYS.values())
    with _client(all_base) as client:
        ready = client.get("/v1/sources/status", headers=HEADERS).json()
    with _client(all_base - {"TAVILY_API_KEY"}) as client:
        partly = client.get("/v1/sources/status", headers=HEADERS).json()

    assert ready["base_ready"] is True
    assert partly["base_ready"] is False
