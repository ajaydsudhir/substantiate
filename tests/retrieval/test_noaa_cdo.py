"""NOAA CDO (task 8.12): records from a documented-format GHCND response.

Fixture tests/retrieval/fixtures/government/noaa_cdo_tmax.json is built from the
documented JSON shape, not captured live: no NOAA_CDO_TOKEN was available. The live
check waits for the owner's token.
"""

from datetime import date
from pathlib import Path

import httpx
import pytest

from substantiate.domain.enums import SourceType
from substantiate.retrieval.providers.base import IntervalLimiter, ProviderError
from substantiate.retrieval.providers.noaa_cdo import NoaaCdoProvider, topics_in

FIXTURE = Path(__file__).parent / "fixtures" / "government" / "noaa_cdo_tmax.json"
TOKEN = "noaa-test-token-value"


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


def _provider(client: httpx.Client) -> NoaaCdoProvider:
    return NoaaCdoProvider(
        client, token=TOKEN, today=date(2026, 12, 31), limiter=_limiter()
    )


def test_record_carries_datatype_station_date_and_value() -> None:
    results = _provider(_client()).search("united states temperature")
    assert len(results) == 1
    first = results[0]
    assert first.source_type is SourceType.OFFICIAL_REPORT
    assert first.published_on == date(2026, 12, 29)
    assert first.record_text is not None
    assert "TMAX" in first.record_text
    assert "GHCND:USW00094728" in first.record_text
    assert "12.2" in first.record_text
    assert "Licence unverified" in first.record_text


def test_token_is_a_header_and_never_in_the_url() -> None:
    seen: list[httpx.Request] = []
    _provider(_client(seen=seen)).search("united states temperature")
    request = seen[0]
    assert request.headers["token"] == TOKEN
    assert TOKEN not in str(request.url)
    assert request.url.params["datasetid"] == "GHCND"
    assert request.url.params["locationid"] == "FIPS:US"
    assert request.url.params["units"] == "metric"


def test_query_without_us_word_or_topic_makes_no_request() -> None:
    seen: list[httpx.Request] = []
    provider = _provider(_client(seen=seen))
    assert provider.search("temperature in france") == []
    assert provider.search("united states stock prices") == []
    assert seen == []


def test_empty_window_is_no_data_not_an_error() -> None:
    assert _provider(_client(b"{}")).search("united states rain") == []


def test_error_message_never_contains_the_token() -> None:
    with pytest.raises(ProviderError) as caught:
        _provider(_client(status=401)).search("united states temperature")
    assert "HTTP 401" in str(caught.value)
    assert TOKEN not in str(caught.value)


def test_non_numeric_value_is_skipped() -> None:
    body = b'{"results":[{"date":"2026-12-29T00:00:00","station":"x","value":null}]}'
    assert _provider(_client(body)).search("united states temperature") == []


def test_blank_token_is_rejected() -> None:
    with pytest.raises(ValueError):
        NoaaCdoProvider(_client(), token="  ")


def test_topics_map_words_to_datatypes() -> None:
    assert topics_in("united states rain and cold") == [
        ("TMIN", "daily minimum temperature"),
        ("PRCP", "daily precipitation"),
    ]
