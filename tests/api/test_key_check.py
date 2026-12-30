"""Base keys are checked before an ask starts a run: a missing key is a 422 that names
the variable, and no investigation row or daily-cap reservation is made."""

from typing import Any
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

from substantiate.api.app import create_app
from substantiate.api.composition import build_key_check
from substantiate.llm.keys import MissingKeyError
from substantiate.settings import Settings

API_KEY = "a" * 40
HEADERS = {"X-API-Key": API_KEY}
BASE_VARS = ("OPENAI_API_KEY", "ANTHROPIC_API_KEY", "GEMINI_API_KEY", "TAVILY_API_KEY")


def _clear_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for var in BASE_VARS:
        monkeypatch.delenv(var, raising=False)


def _settings(**keys: Any) -> Settings:
    return Settings(
        _env_file=None,
        database_url="postgresql://u:p@localhost/substantiate_test",
        **keys,
    )


def _all_base_keys() -> dict[str, str]:
    return {
        "openai_api_key": "sk-openai-test-value",
        "anthropic_api_key": "sk-ant-test-value",
        "gemini_api_key": "gemini-test-value",
        "tavily_api_key": "tvly-test-value",
    }


@pytest.mark.parametrize("missing", BASE_VARS)
def test_each_missing_base_key_is_named(
    monkeypatch: pytest.MonkeyPatch, missing: str
) -> None:
    # Base keys are mandatory: a fallback provider does not replace a missing one.
    _clear_env(monkeypatch)
    keys = _all_base_keys()
    keys.pop(missing.lower())
    check = build_key_check(_settings(**keys))

    with pytest.raises(MissingKeyError) as raised:
        check({})

    assert missing in raised.value.variables
    assert raised.value.variables == (missing,)


def test_base_keys_in_settings_count_as_configured(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # The .env values reach the check through Settings, not only the process env.
    _clear_env(monkeypatch)
    check = build_key_check(_settings(**_all_base_keys()))

    check({})  # no request keys needed


def test_request_keys_satisfy_the_check_without_settings(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _clear_env(monkeypatch)
    check = build_key_check(_settings())
    supplied = {
        "openai": "sk-openai-test-value",
        "anthropic": "sk-ant-test-value",
        "gemini": "gemini-test-value",
        "tavily": "tvly-test-value",
    }

    check(supplied)


def test_an_ask_with_a_missing_key_is_refused_before_any_run(
    migrated_engine: Engine,
) -> None:
    runs: list[Any] = []

    def runner(*args: Any, **kwargs: Any) -> None:
        runs.append(args)

    def check(_supplied: Any) -> None:
        raise MissingKeyError(("TAVILY_API_KEY",))

    app = create_app(
        migrated_engine,
        runner=runner,  # ty: ignore[invalid-argument-type]
        api_keys=frozenset({API_KEY}),
        key_check=check,
    )
    with TestClient(app) as client:
        session = client.post("/v1/sessions", headers=HEADERS).json()["id"]
        refused = client.post(
            f"/v1/sessions/{session}/ask", headers=HEADERS, json={"query": "q"}
        )

    assert refused.status_code == 422
    assert "TAVILY_API_KEY" in refused.json()["detail"]
    assert runs == []
    with migrated_engine.connect() as conn:
        rows = conn.execute(
            text("select count(*) from session.investigations")
        ).scalar_one()
    assert rows == 0


def test_an_ask_that_passes_the_check_starts_a_run(migrated_engine: Engine) -> None:
    started: list[UUID] = []

    def runner(investigation_id: UUID, *_args: Any, **_kwargs: Any) -> None:
        started.append(investigation_id)

    app = create_app(
        migrated_engine,
        runner=runner,  # ty: ignore[invalid-argument-type]
        api_keys=frozenset({API_KEY}),
        key_check=lambda _supplied: None,
    )
    with TestClient(app) as client:
        session = client.post("/v1/sessions", headers=HEADERS).json()["id"]
        accepted = client.post(
            f"/v1/sessions/{session}/ask", headers=HEADERS, json={"query": "q"}
        )

    assert accepted.status_code == 202
