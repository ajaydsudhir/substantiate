"""News and reference connectors (task 8.17).

GDELT, Wikipedia, Wikidata and Stack Exchange. Fixtures are live captures trimmed to two
items (GDELT was captured after a 5 s wait; the first attempt returned HTTP 429). Tests
use MockTransport and never reach the network.
"""

from datetime import date
from pathlib import Path

import httpx
import pytest

from substantiate.domain.enums import SourceType
from substantiate.retrieval.providers.base import IntervalLimiter, ProviderError
from substantiate.retrieval.providers.gdelt import GdeltProvider
from substantiate.retrieval.providers.stackexchange import StackExchangeProvider
from substantiate.retrieval.providers.wikidata import WikidataProvider
from substantiate.retrieval.providers.wikipedia import WikipediaProvider

FIXTURES = Path(__file__).parent / "fixtures" / "datasets_news"


def _limiter() -> IntervalLimiter:
    return IntervalLimiter(0.0, clock=lambda: 0.0, sleep=lambda _: None)


def _client(body: bytes, status: int = 200, seen: list[httpx.Request] | None = None):
    def handle(request: httpx.Request) -> httpx.Response:
        if seen is not None:
            seen.append(request)
        return httpx.Response(status, content=body)

    return httpx.Client(transport=httpx.MockTransport(handle))


def _fixture(name: str) -> bytes:
    return (FIXTURES / name).read_bytes()


# GDELT ----------------------------------------------------------------------------


def test_gdelt_articles_carry_outlet_and_parsed_date() -> None:
    results = GdeltProvider(
        _client(_fixture("gdelt_artlist_live.json")), limiter=_limiter()
    ).search("earthquake news")
    assert len(results) == 2
    assert results[0].source_type is SourceType.NEWS_ARTICLE
    assert results[0].url.startswith("https://")
    assert "Source: GDELT Project" in (results[0].record_text or "")
    assert results[0].published_on is not None


def test_gdelt_has_a_five_second_interval() -> None:
    sleeps: list[float] = []
    now = [0.0]

    def clock() -> float:
        return now[0]

    def sleep(seconds: float) -> None:
        sleeps.append(seconds)
        now[0] += seconds

    limiter = IntervalLimiter(5.0, clock=clock, sleep=sleep)
    body = _fixture("gdelt_artlist_live.json")
    provider = GdeltProvider(_client(body), limiter=limiter)
    provider.search("news on floods")
    provider.search("news on fires")
    assert sleeps and sleeps[-1] == pytest.approx(5.0)


def test_gdelt_429_is_reported_not_retried() -> None:
    client = _client(b"Please limit requests to one every 5 seconds", status=429)
    with pytest.raises(ProviderError, match="HTTP 429"):
        GdeltProvider(client, limiter=_limiter()).search("news on floods")


def test_gdelt_skipped_without_news_trigger() -> None:
    seen: list[httpx.Request] = []
    client = _client(b"{}", seen=seen)
    assert GdeltProvider(client, limiter=_limiter()).search("boiling point") == []
    assert seen == []


# Wikipedia ------------------------------------------------------------------------


def test_wikipedia_snippets_are_stripped_and_linked() -> None:
    results = WikipediaProvider(
        _client(_fixture("wikipedia_search_live.json")), limiter=_limiter()
    ).search("Ada Lovelace")
    first = results[0]
    assert first.url == "https://en.wikipedia.org/wiki/Ada_Lovelace"
    assert "<span" not in first.snippet
    assert first.source_type is SourceType.WIKI_ARTICLE
    assert "CC BY-SA 4.0" in (first.record_text or "")


def test_wikipedia_rejects_a_missing_search_list() -> None:
    with pytest.raises(ProviderError, match="no search list"):
        WikipediaProvider(_client(b"{}"), limiter=_limiter()).search("x")


# Wikidata -------------------------------------------------------------------------


def test_wikidata_entities_give_id_label_and_url() -> None:
    results = WikidataProvider(
        _client(_fixture("wikidata_search_live.json")), limiter=_limiter()
    ).search("Ada Lovelace")
    first = results[0]
    assert first.origin == "wikidata:Q7259"
    assert first.url == "https://www.wikidata.org/wiki/Q7259"
    assert "Ada Lovelace" in (first.record_text or "")
    assert "CC0" in (first.record_text or "")


# Stack Exchange -------------------------------------------------------------------


def test_stackexchange_questions_record_score_and_date() -> None:
    results = StackExchangeProvider(
        _client(_fixture("stackexchange_search_live.json")), limiter=_limiter()
    ).search("python list comprehension")
    first = results[0]
    assert first.source_type is SourceType.FORUM_POST
    assert first.published_on == date(2010, 11, 23)
    assert "Score 1749" in (first.record_text or "")


def test_stackexchange_key_goes_in_query_and_error_names_only_the_id() -> None:
    seen: list[httpx.Request] = []
    client = _client(_fixture("stackexchange_search_live.json"), seen=seen)
    StackExchangeProvider(client, key="se-test-key", limiter=_limiter()).search("x")
    assert "key=se-test-key" in str(seen[0].url)

    error = b'{"error_id": 502, "error_message": "throttle_violation echo q=x"}'
    with pytest.raises(ProviderError) as raised:
        StackExchangeProvider(_client(error), limiter=_limiter()).search("x")
    assert str(raised.value) == "Stack Exchange error 502"
