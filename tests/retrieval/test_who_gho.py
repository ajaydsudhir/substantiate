"""WHO GHO (task 8.7): indicator search and latest values from live-captured responses.

Fixtures captured 2026-12-31 (tests/retrieval/fixtures/health).
"""

from pathlib import Path

import httpx
import pytest

from substantiate.domain.enums import SourceType
from substantiate.retrieval.providers.base import IntervalLimiter, ProviderError
from substantiate.retrieval.providers.who_gho import WhoGhoProvider, indicator_terms

FIXTURE = Path(__file__).parent / "fixtures" / "health"


def _limiter() -> IntervalLimiter:
    return IntervalLimiter(0.0, clock=lambda: 0.0, sleep=lambda _: None)


def _client(*, status: int = 200) -> tuple[httpx.Client, list[httpx.Request]]:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if status != 200:
            return httpx.Response(status, text="error")
        if request.url.path.endswith("/Indicator"):
            name = "gho_indicators_tobacco.json"
        else:
            name = "gho_values_smoking_deu.json"
        return httpx.Response(200, content=(FIXTURE / name).read_bytes())

    return httpx.Client(transport=httpx.MockTransport(handler)), seen


def test_terms_skip_countries_and_common_words() -> None:
    assert indicator_terms("Germany tobacco smoking trends") == ["tobacco", "smoking"]
    assert indicator_terms("united kingdom tobacco") == ["tobacco"]


def test_country_query_adds_latest_value_to_the_indicator_record() -> None:
    client, seen = _client()
    results = WhoGhoProvider(client, limiter=_limiter()).search(
        "tobacco smoking in Germany"
    )
    assert results, "expected indicator records"
    record = results[0]
    assert record.source_type is SourceType.OFFICIAL_DOCUMENTATION
    assert record.record_text is not None
    assert "for DEU, latest values:" in record.record_text
    assert "2025:" in record.record_text
    assert "Source: WHO Global Health Observatory" in record.record_text
    values = [r for r in seen if "SpatialDim" in str(r.url.params)]
    assert values, "a country query must request values filtered by ISO3 code"


def test_indicator_without_country_is_named_not_valued() -> None:
    client, seen = _client()
    results = WhoGhoProvider(client, limiter=_limiter()).search("tobacco smoking")
    assert results
    assert all("none were fetched" in r.record_text for r in results if r.record_text)
    assert not any("SpatialDim" in str(r.url.params) for r in seen)


def test_values_request_excludes_projected_years() -> None:
    client, seen = _client()
    WhoGhoProvider(client, limiter=_limiter()).search("tobacco smoking Germany")
    filters = [str(r.url.params) for r in seen if "SpatialDim" in str(r.url.params)]
    assert filters
    assert all("TimeDim+le+" in f or "TimeDim le" in f for f in filters)


def test_duplicate_indicators_across_terms_are_recorded_once() -> None:
    client, _ = _client()
    results = WhoGhoProvider(client, limiter=_limiter()).search("tobacco smoking")
    codes = [r.origin for r in results]
    assert len(codes) == len(set(codes))


def test_http_error_is_named_without_the_url() -> None:
    client, _ = _client(status=503)
    with pytest.raises(ProviderError, match="HTTP 503") as error:
        WhoGhoProvider(client, limiter=_limiter()).search("tobacco smoking")
    assert "ghoapi" not in str(error.value)


def test_blank_query_is_rejected() -> None:
    client, _ = _client()
    with pytest.raises(ValueError):
        WhoGhoProvider(client, limiter=_limiter()).search(" ")
