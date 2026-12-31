"""USGS earthquakes (task 8.12): event records from a live-captured GeoJSON response.

Fixture captured 2026-12-31 (tests/retrieval/fixtures/packages/usgs_quakes.json).
"""

from datetime import date
from pathlib import Path

import httpx
import pytest

from substantiate.domain.enums import SourceType
from substantiate.retrieval.providers.base import IntervalLimiter, ProviderError
from substantiate.retrieval.providers.usgs import UsgsQuakeProvider

FIXTURE = Path(__file__).parent / "fixtures" / "packages" / "usgs_quakes.json"


def _limiter() -> IntervalLimiter:
    return IntervalLimiter(0.0, clock=lambda: 0.0, sleep=lambda _: None)


def _client() -> tuple[httpx.Client, list[httpx.Request]]:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, content=FIXTURE.read_bytes())

    return httpx.Client(transport=httpx.MockTransport(handler)), seen


def test_quake_query_returns_cited_events() -> None:
    client, _ = _client()
    provider = UsgsQuakeProvider(
        client, limiter=_limiter(), today=lambda: date(2026, 12, 31)
    )
    results = provider.search("recent earthquakes in Indonesia")
    assert results
    record = results[0]
    assert record.source_type is SourceType.OFFICIAL_REPORT
    assert record.url.startswith("https://earthquake.usgs.gov/earthquakes/eventpage/")
    assert record.record_text is not None
    assert "Magnitude 6.0" in record.record_text
    assert "(public domain); credit the USGS" in record.record_text


def test_query_without_quake_words_makes_no_request() -> None:
    client, seen = _client()
    provider = UsgsQuakeProvider(
        client, limiter=_limiter(), today=lambda: date(2026, 12, 31)
    )
    assert provider.search("aspirin dosage") == []
    assert seen == []


def test_lookback_window_starts_a_year_before_today() -> None:
    client, seen = _client()
    UsgsQuakeProvider(
        client, limiter=_limiter(), today=lambda: date(2026, 12, 31)
    ).search("earthquake")
    assert seen[0].url.params["starttime"] == "2025-12-31"
    assert seen[0].url.params["minmagnitude"] == "4.5"


def test_error_status_is_a_provider_error() -> None:
    client = httpx.Client(transport=httpx.MockTransport(lambda _: httpx.Response(503)))
    with pytest.raises(ProviderError, match="HTTP 503"):
        UsgsQuakeProvider(client, limiter=_limiter()).search("earthquake")
