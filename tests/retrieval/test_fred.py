from datetime import date

import httpx
import pytest

from substantiate.domain.enums import SourceType
from substantiate.retrieval.providers.base import IntervalLimiter, ProviderError
from substantiate.retrieval.providers.fred import FredProvider

KEY = "fakekey0123456789abcdefghijklmn"  # not a real key; fixtures only
SEARCH = {
    "seriess": [
        {
            "id": "GDP",
            "title": "Gross Domestic Product",
            "frequency": "Quarterly",
            "units": "Billions of Dollars",
            "observation_end": "2024-07-01",
            "last_updated": "2024-10-30 07:32:01-05",
        },
        {"title": "no id, skipped"},
    ]
}
OBSERVATIONS = {
    "observations": [
        {
            "realtime_start": "2024-01-01",
            "realtime_end": "2024-01-31",
            "date": "2023-10-01",
            "value": "27360.0",
        },
        {
            "realtime_start": "2024-01-01",
            "realtime_end": "2024-01-31",
            "date": "2023-07-01",
            "value": ".",
        },
        {"date": "bad"},
    ]
}


def _provider(seen: list[httpx.Request], key: str | None = KEY) -> FredProvider:
    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if request.url.path.endswith("/series/search"):
            return httpx.Response(200, json=SEARCH)
        return httpx.Response(200, json=OBSERVATIONS)

    client = httpx.Client(transport=httpx.MockTransport(handler))
    return FredProvider(client, api_key=key, limiter=IntervalLimiter(0.0))


def test_disabled_without_key_makes_no_request() -> None:
    seen: list[httpx.Request] = []
    for key in (None, "   "):
        provider = _provider(seen, key=key)
        assert not provider.enabled
        assert provider.search("gdp") == []
        assert provider.observations("GDP") == []
    assert seen == []


def test_search_sends_key_and_returns_series_with_urls() -> None:
    seen: list[httpx.Request] = []
    results = _provider(seen).search("gross domestic product")

    assert seen[0].url.params["api_key"] == KEY
    assert seen[0].url.params["file_type"] == "json"
    assert [r.title for r in results] == ["Gross Domestic Product (GDP)"]
    assert results[0].url == "https://fred.stlouisfed.org/series/GDP"
    assert results[0].origin == "fred:GDP"
    assert results[0].source_type is SourceType.OFFICIAL_REPORT
    assert results[0].published_on == date(2024, 10, 30)


def test_observations_pass_vintage_window_and_parse_values() -> None:
    seen: list[httpx.Request] = []
    rows = _provider(seen).observations(
        "GDP",
        realtime_start=date(2024, 1, 1),
        realtime_end=date(2024, 1, 31),
    )

    params = seen[0].url.params
    assert params["realtime_start"] == "2024-01-01"
    assert params["realtime_end"] == "2024-01-31"
    assert [row.value for row in rows] == [27360.0, None]
    assert rows[0].date == date(2023, 10, 1)
    assert rows[0].realtime_end == date(2024, 1, 31)


def test_http_error_does_not_expose_the_key() -> None:
    client = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(500)))
    provider = FredProvider(client, api_key=KEY, limiter=IntervalLimiter(0.0))

    with pytest.raises(ProviderError) as raised:
        provider.search("gdp")

    assert KEY not in str(raised.value)
    assert raised.value.__cause__ is None


def test_transport_error_does_not_expose_the_key() -> None:
    def fail(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError(f"refused: {request.url}")

    client = httpx.Client(transport=httpx.MockTransport(fail))
    provider = FredProvider(client, api_key=KEY, limiter=IntervalLimiter(0.0))

    with pytest.raises(ProviderError) as raised:
        provider.search("gdp")

    assert KEY not in str(raised.value)
    assert raised.value.__cause__ is None
