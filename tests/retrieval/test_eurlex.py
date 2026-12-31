"""EUR-Lex (task 8.9): act identifiers from a live-captured CELLAR SPARQL response.

Fixture captured 2026-12-31
(tests/retrieval/fixtures/law/eurlex_sparql_data_protection.json).
"""

from datetime import date
from pathlib import Path

import httpx
import pytest

from substantiate.retrieval.providers.base import IntervalLimiter, ProviderError
from substantiate.retrieval.providers.eurlex import (
    EurLexProvider,
    build_query,
    title_terms,
)

FIXTURE = (
    Path(__file__).parent / "fixtures" / "law" / "eurlex_sparql_data_protection.json"
)


def _limiter() -> IntervalLimiter:
    return IntervalLimiter(0.0, clock=lambda: 0.0, sleep=lambda _: None)


def _client(body: bytes | None = None, status: int = 200) -> httpx.Client:
    payload = FIXTURE.read_bytes() if body is None else body
    return httpx.Client(
        transport=httpx.MockTransport(lambda _: httpx.Response(status, content=payload))
    )


def test_terms_are_plain_lowercase_words_only() -> None:
    assert title_terms("EU data protection law?") == ["data", "protection", "law"]
    # A quote or SPARQL keyword in the query must not reach the query text.
    assert title_terms('x"} DROP ALL') == ["drop", "all"]
    assert title_terms("a b") == []


def test_query_has_one_filter_per_term() -> None:
    sparql = build_query(["data", "protection"])
    assert 'CONTAINS(LCASE(STR(?title)), "data")' in sparql
    assert 'CONTAINS(LCASE(STR(?title)), "protection")' in sparql
    assert "ORDER BY DESC(?date)" in sparql


def test_act_record_has_celex_title_date_and_link() -> None:
    results = EurLexProvider(_client(), limiter=_limiter()).search("data protection")
    assert len(results) == 3
    first = results[0]
    assert first.origin == "eurlex:92012E004325"
    assert first.published_on == date(2012, 4, 25)
    assert first.url == (
        "https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=CELEX:92012E004325"
    )
    assert first.record_text is not None
    assert "Identification only" in first.record_text


def test_celex_with_brackets_is_percent_encoded_in_the_link() -> None:
    results = EurLexProvider(_client(), limiter=_limiter()).search("data protection")
    opinion = next(r for r in results if "52009XX1117" in r.origin)
    assert "%2801%29" in opinion.url


def test_no_usable_terms_returns_no_records_without_a_request() -> None:
    calls: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return httpx.Response(200, content=b"{}")

    client = httpx.Client(transport=httpx.MockTransport(handler))
    assert EurLexProvider(client, limiter=_limiter()).search("a b") == []
    assert calls == []


def test_error_status_is_a_provider_error() -> None:
    with pytest.raises(ProviderError, match="HTTP 503"):
        EurLexProvider(_client(status=503), limiter=_limiter()).search("data")


def test_blank_query_is_rejected() -> None:
    with pytest.raises(ValueError):
        EurLexProvider(_client(), limiter=_limiter()).search(" ")
