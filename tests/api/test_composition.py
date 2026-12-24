import pytest
from sqlalchemy import Engine

from substantiate.api.composition import (
    _MissingSearchKey,
    build_run_investigation,
    production_app,
)
from substantiate.retrieval.providers.base import ProviderError
from substantiate.settings import Settings


def test_missing_search_key_reports_a_provider_error_without_the_key() -> None:
    with pytest.raises(ProviderError, match="TAVILY_API_KEY is not set"):
        _MissingSearchKey().search("tool x json")


def test_runner_builds_without_network_or_keys(migrated_engine: Engine) -> None:
    settings = Settings(database_url="postgresql://u:p@localhost/substantiate_test")

    runner = build_run_investigation(settings, migrated_engine)

    assert callable(runner)


def test_production_refuses_to_start_without_api_keys(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("DATABASE_URL", "postgresql://u:p@127.0.0.1:1/substantiate")
    monkeypatch.setenv("API_KEYS", "")  # an empty value overrides any .env entry

    with pytest.raises(RuntimeError, match="API_KEYS is not set"):
        production_app()
