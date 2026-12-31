"""US Census (task 8.12): records from a documented-format ACS table.

Fixture tests/retrieval/fixtures/government/census_acs_population.json is built from the
documented header-and-rows format, not captured live: no CENSUS_API_KEY was available.
The live check waits for the owner's key.
"""

from datetime import date
from pathlib import Path

import httpx
import pytest

from substantiate.domain.enums import SourceType
from substantiate.retrieval.providers.base import IntervalLimiter, ProviderError
from substantiate.retrieval.providers.census import (
    ATTRIBUTION,
    CensusProvider,
    topics_in,
)

FIXTURE = (
    Path(__file__).parent / "fixtures" / "government" / "census_acs_population.json"
)
KEY = "census-test-key-value"


def _limiter() -> IntervalLimiter:
    return IntervalLimiter(0.0, clock=lambda: 0.0, sleep=lambda _: None)


def _client(
    body: bytes | None = None,
    status: int = 200,
    seen: list[httpx.Request] | None = None,
) -> httpx.Client:
    payload = FIXTURE.read_bytes() if body is None else body

    def handle(request: httpx.Request) -> httpx.Response:
        if seen is not None:
            seen.append(request)
        return httpx.Response(status, content=payload)

    return httpx.Client(transport=httpx.MockTransport(handle))


def _provider(client: httpx.Client) -> CensusProvider:
    return CensusProvider(
        client, api_key=KEY, today=date(2026, 12, 31), limiter=_limiter()
    )


def test_record_carries_value_year_and_required_attribution() -> None:
    results = _provider(_client()).search("united states population")
    assert len(results) == 1
    first = results[0]
    assert first.source_type is SourceType.OFFICIAL_REPORT
    assert first.record_text is not None
    assert "ACS 5-year 2024" in first.record_text
    assert "334,914,895" in first.record_text
    assert ATTRIBUTION in first.record_text


def test_request_uses_the_documented_national_endpoint_and_variable() -> None:
    seen: list[httpx.Request] = []
    _provider(_client(seen=seen)).search("united states population")
    url = seen[0].url
    assert url.path == "/data/2024/acs/acs5"
    assert url.params["get"] == "NAME,B01003_001E"
    assert url.params["for"] == "us:1"


def test_no_topic_or_no_us_word_makes_no_request() -> None:
    seen: list[httpx.Request] = []
    provider = _provider(_client(seen=seen))
    assert provider.search("population of france") == []
    assert provider.search("united states weather") == []
    assert seen == []


def test_error_message_never_contains_the_key() -> None:
    with pytest.raises(ProviderError) as caught:
        _provider(_client(status=400)).search("united states population")
    assert "HTTP 400" in str(caught.value)
    assert KEY not in str(caught.value)


def test_unavailable_sentinel_value_is_skipped() -> None:
    body = b'[["NAME","B01003_001E","us"],["United States","-666666666","1"]]'
    assert _provider(_client(body)).search("united states population") == []


def test_missing_variable_column_is_a_provider_error() -> None:
    body = b'[["NAME","OTHER","us"],["United States","1","1"]]'
    with pytest.raises(ProviderError, match="lacks the requested variable"):
        _provider(_client(body)).search("united states population")


def test_blank_key_is_rejected() -> None:
    with pytest.raises(ValueError):
        CensusProvider(_client(), api_key="  ")


def test_topics_need_a_us_word() -> None:
    assert topics_in("united states income") == [
        ("B19013_001E", "median household income (dollars)")
    ]
    assert topics_in("income in france") == []
