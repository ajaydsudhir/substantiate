import sys

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import Engine

from substantiate.api.composition import (
    KNOWLEDGE_K,
    _scholarly_registry,
    build_run_investigation,
    production_app,
)
from substantiate.api.web_search import MissingSearchKey
from substantiate.orchestration.work import MAX_PAIRS_PER_CLAIM
from substantiate.retrieval.providers.base import ProviderError
from substantiate.retrieval.providers.github import GitHubProvider
from substantiate.settings import Settings


def test_missing_search_key_reports_a_provider_error_without_the_key() -> None:
    with pytest.raises(ProviderError, match="no web search key is set"):
        MissingSearchKey().search("tool x json")


def test_runner_builds_without_network_or_keys(
    migrated_engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Nothing is loaded at build time, so this runs without the ml group (torch).
    monkeypatch.setitem(sys.modules, "torch", None)
    settings = Settings(
        database_url="postgresql://u:p@localhost/substantiate_test",
        embedding_device="cpu",
    )

    runner = build_run_investigation(settings, migrated_engine)

    assert callable(runner)


def test_production_app_serves_health_without_the_ml_group(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # CI installs the app group only. Torch must not be needed to start the API.
    monkeypatch.setitem(sys.modules, "torch", None)
    monkeypatch.setenv("DATABASE_URL", "postgresql://u:p@127.0.0.1:1/substantiate")
    monkeypatch.setenv("API_KEYS", "k" * 40)
    monkeypatch.setenv("EMBEDDING_DEVICE", "cpu")

    with TestClient(production_app()) as client:
        assert client.get("/v1/health").json() == {"status": "ok"}


def test_production_refuses_to_start_without_api_keys(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("DATABASE_URL", "postgresql://u:p@127.0.0.1:1/substantiate")
    monkeypatch.setenv("API_KEYS", "")  # an empty value overrides any .env entry

    with pytest.raises(RuntimeError, match="API_KEYS is not set"):
        production_app()


PAPER = {
    "paperId": "abc",
    "title": "Structured output in language models",
    "url": "https://www.semanticscholar.org/paper/abc",
    "abstract": "We study JSON output.",
    "externalIds": {},
    "publicationTypes": None,
}


def _s2_http(seen: list[httpx.Request]) -> httpx.Client:
    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if request.url.host == "api.semanticscholar.org":
            return httpx.Response(200, json={"data": [PAPER]})
        return httpx.Response(404, json={})

    return httpx.Client(transport=httpx.MockTransport(handler))


@pytest.mark.parametrize("key", [None, "s2-" + "k" * 32])
def test_scholarly_registry_searches_semantic_scholar_with_the_configured_key(
    key: str | None,
) -> None:
    seen: list[httpx.Request] = []
    http = _s2_http(seen)
    settings = Settings(
        database_url="postgresql://u:p@localhost/substantiate_test",
        semantic_scholar_api_key=None if key is None else SecretStr(key),
    )

    outcome = _scholarly_registry(settings, http, GitHubProvider(http)).search(
        "tool x json"
    )

    s2 = [r for r in seen if r.url.host == "api.semanticscholar.org"]
    assert len(s2) == 1
    assert s2[0].headers.get("x-api-key") == key
    assert [r.provider for r in outcome.results] == ["semantic_scholar"]


@pytest.mark.parametrize("mailto", [None, "  ", "ops@example.org"])
def test_crossref_sends_mailto_only_when_configured(mailto: str | None) -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(404, json={})

    http = httpx.Client(transport=httpx.MockTransport(handler))
    settings = Settings(
        database_url="postgresql://u:p@localhost/substantiate_test",
        crossref_mailto=mailto,
    )
    _scholarly_registry(settings, http, GitHubProvider(http)).search("tool x json")

    crossref = [r for r in seen if r.url.host == "api.crossref.org"]
    assert crossref, "Crossref should be queried"
    sent = crossref[0].url.params.get("mailto")
    expected = mailto.strip() if mailto and mailto.strip() else None
    assert sent == expected


def test_every_stored_candidate_is_checked_in_the_first_round() -> None:
    # Stored candidates are verified first. A candidate count above the per-claim
    # round cap would leave the lowest-ranked stored passages for a later round.
    assert KNOWLEDGE_K <= MAX_PAIRS_PER_CLAIM
