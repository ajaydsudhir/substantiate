"""PubMed and PMC (task 8.5): search, abstracts, open-access JATS, key safety.

Fixtures are real NCBI responses captured 2026-12-31 (tests/retrieval/fixtures/pubmed).
"""

import json
from pathlib import Path

import httpx
import pytest

from substantiate.domain.enums import SourceType
from substantiate.retrieval.providers.base import IntervalLimiter, ProviderError
from substantiate.retrieval.providers.pubmed import PubMedProvider

FIXTURE = Path(__file__).parent / "fixtures" / "pubmed"
KEY = "fakekey0123456789abcdefghijklmn"  # not a real key; fixtures only


def _limiter() -> IntervalLimiter:
    return IntervalLimiter(0.0, clock=lambda: 0.0, sleep=lambda _: None)


def _client(
    *, esearch: bytes | None = None, esummary_error: bool = False
) -> tuple[httpx.Client, list[httpx.Request]]:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if request.url.path.endswith("esearch.fcgi"):
            body = esearch or (FIXTURE / "esearch.json").read_bytes()
            return httpx.Response(200, content=body)
        if request.url.params.get("db") == "pmc":
            return httpx.Response(
                200, content=(FIXTURE / "pmc_PMC10238539.xml").read_bytes()
            )
        return httpx.Response(200, content=(FIXTURE / "efetch_pubmed.xml").read_bytes())

    return httpx.Client(transport=httpx.MockTransport(handler)), seen


def test_results_carry_abstracts_and_open_access_full_text_only_when_available() -> (
    None
):
    client, seen = _client()
    provider = PubMedProvider(client, limiter=_limiter())

    results = provider.search("immunotherapy melanoma")

    assert len(results) == 3
    assert all(r.source_type is SourceType.PEER_REVIEWED_PAPER for r in results)
    assert all(r.snippet for r in results)
    with_full_text = [r for r in results if r.full_text_xml is not None]
    assert len(with_full_text) == 1
    pmc_calls = [r for r in seen if r.url.params.get("db") == "pmc"]
    assert len(pmc_calls) == 1, "only articles with a PMC copy are fetched"


def test_origin_is_the_doi_when_known_and_the_page_otherwise() -> None:
    client, _ = _client()
    results = PubMedProvider(client, limiter=_limiter()).search("immunotherapy")

    assert results[0].origin == "https://doi.org/10.1097/RLU.0000000000006804"
    assert results[0].url == "https://pubmed.ncbi.nlm.nih.gov/43257784/"


def test_full_text_limit_zero_fetches_no_full_text() -> None:
    client, seen = _client()
    provider = PubMedProvider(client, full_text_limit=0, limiter=_limiter())

    results = provider.search("immunotherapy")

    assert all(r.full_text_xml is None for r in results)
    assert not [r for r in seen if r.url.params.get("db") == "pmc"]


def test_api_key_is_sent_as_a_parameter_and_never_in_errors() -> None:
    client, seen = _client()
    PubMedProvider(client, api_key=KEY, limiter=_limiter()).search("immunotherapy")
    assert all(r.url.params.get("api_key") == KEY for r in seen)
    assert all(r.url.params.get("tool") == "substantiate" for r in seen)

    def failing(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError(f"refused: {request.url}")

    broken = httpx.Client(transport=httpx.MockTransport(failing))
    with pytest.raises(ProviderError) as raised:
        PubMedProvider(broken, api_key=KEY, limiter=_limiter()).search("x")
    assert KEY not in str(raised.value)
    assert raised.value.__cause__ is None


def test_esearch_error_is_a_provider_error() -> None:
    client, _ = _client(
        esearch=json.dumps({"esearchresult": {"ERROR": "bad"}}).encode()
    )

    with pytest.raises(ProviderError):
        PubMedProvider(client, limiter=_limiter()).search("x")


def test_no_hits_gives_no_results_and_no_article_fetch() -> None:
    client, seen = _client(
        esearch=json.dumps({"esearchresult": {"idlist": []}}).encode()
    )

    assert PubMedProvider(client, limiter=_limiter()).search("nothing") == []
    assert len(seen) == 1


def test_blank_query_is_rejected() -> None:
    client, _ = _client()
    with pytest.raises(ValueError):
        PubMedProvider(client, limiter=_limiter()).search("  ")
