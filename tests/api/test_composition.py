import pytest
from sqlalchemy import Engine

from substantiate.api.composition import _MissingSearchKey, build_run_investigation
from substantiate.retrieval.providers.base import ProviderError
from substantiate.settings import Settings


def test_missing_search_key_reports_a_provider_error_without_the_key() -> None:
    with pytest.raises(ProviderError, match="TAVILY_API_KEY is not set"):
        _MissingSearchKey().search("tool x json")


def test_runner_builds_without_network_or_keys(migrated_engine: Engine) -> None:
    settings = Settings(database_url="postgresql://u:p@localhost/substantiate_test")

    runner = build_run_investigation(settings, migrated_engine)

    assert callable(runner)
