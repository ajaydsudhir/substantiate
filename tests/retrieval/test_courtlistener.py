"""CourtListener (task 8.8): opinion records, token header, limits.

The fixture is built from the documented v4 field names, not captured live (the
endpoint needs a token). See tests/retrieval/fixtures/law/.
"""

import json
from datetime import date
from pathlib import Path

import httpx
import pytest

from substantiate.domain.enums import SourceType
from substantiate.retrieval.providers.base import IntervalLimiter, ProviderError
from substantiate.retrieval.providers.courtlistener import (
    DAILY_CAP,
    CourtListenerProvider,
)

FIXTURE = (
    Path(__file__).parent / "fixtures" / "law" / "courtlistener_search_documented.json"
)
TOKEN = "fakekey0123456789abcdefghijklmn"  # not a real token; fixtures only


def _limiter() -> IntervalLimiter:
    return IntervalLimiter(0.0, clock=lambda: 0.0, sleep=lambda _: None)


def _client(
    body: bytes | None = None, status: int = 200
) -> tuple[httpx.Client, list[httpx.Request]]:
    seen: list[httpx.Request] = []
    payload = FIXTURE.read_bytes() if body is None else body

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if status != 200:
            return httpx.Response(status, text="error")
        return httpx.Response(200, content=payload)

    return httpx.Client(transport=httpx.MockTransport(handler)), seen


def _provider(
    client: httpx.Client, day: date = date(2026, 12, 31)
) -> CourtListenerProvider:
    return CourtListenerProvider(
        client, token=TOKEN, limiter=_limiter(), today=lambda: day
    )


def test_opinion_record_keeps_citation_court_and_date() -> None:
    client, _ = _client()
    results = _provider(client).search("segregation in public schools")
    assert len(results) == 1
    record = results[0]
    assert record.source_type is SourceType.OFFICIAL_DOCUMENTATION
    assert record.published_on == date(1954, 5, 17)
    assert (
        record.url
        == "https://www.courtlistener.com/opinion/105221/brown-v-board-of-education/"
    )
    assert record.record_text is not None
    assert "347 U.S. 483; 74 S. Ct. 686" in record.record_text
    assert "Supreme Court of the United States, filed 1954-05-17" in record.record_text
    assert "<mark>" not in record.record_text
    assert "Source: CourtListener (Free Law Project)" in record.record_text


def test_token_is_sent_as_authorization_header_not_in_the_url() -> None:
    client, seen = _client()
    _provider(client).search("segregation")
    request = seen[0]
    assert request.headers["Authorization"] == f"Token {TOKEN}"
    assert TOKEN not in str(request.url)
    assert request.url.params["type"] == "o"


def test_http_error_is_named_without_the_token() -> None:
    client, _ = _client(status=401)
    with pytest.raises(ProviderError, match="HTTP 401") as error:
        _provider(client).search("segregation")
    assert TOKEN not in str(error.value)


def test_missing_case_name_rows_are_dropped() -> None:
    body = json.dumps({"results": [{"court": "x"}, {"caseName": "Kept v. Court"}]})
    client, _ = _client(body=body.encode())
    results = _provider(client).search("x")
    assert [r.title for r in results] == ["Kept v. Court (no reporter citation given)"]


def test_unexpected_shape_is_a_provider_error() -> None:
    client, _ = _client(body=b'{"detail": "nope"}')
    with pytest.raises(ProviderError, match="no results list"):
        _provider(client).search("x")


def test_daily_cap_stops_calls_in_this_process() -> None:
    client, seen = _client()
    provider = _provider(client)
    for _ in range(DAILY_CAP):
        provider.search("segregation")
    with pytest.raises(ProviderError, match="daily limit"):
        provider.search("segregation")
    assert len(seen) == DAILY_CAP


def test_daily_cap_resets_on_a_new_day() -> None:
    client, seen = _client()
    day = {"value": date(2026, 12, 31)}
    provider = CourtListenerProvider(
        client,
        token=TOKEN,
        limiter=_limiter(),
        today=lambda: day["value"],
    )
    for _ in range(DAILY_CAP):
        provider.search("segregation")
    day["value"] = date(2027, 1, 1)
    provider.search("segregation")
    assert len(seen) == DAILY_CAP + 1


def test_blank_token_and_blank_query_are_rejected() -> None:
    client, _ = _client()
    with pytest.raises(ValueError):
        CourtListenerProvider(client, token="   ")
    with pytest.raises(ValueError):
        _provider(client).search("  ")
