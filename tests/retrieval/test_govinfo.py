"""GovInfo (task 8.9): package records from a PARTIAL live capture.

Fixture: tests/retrieval/fixtures/law/govinfo_search_copyright_partial.json. The first
result is real; the last field was cut off in the capture. Re-capture with a real key.
"""

import json
from datetime import date
from pathlib import Path

import httpx
import pytest

from substantiate.domain.enums import SourceType
from substantiate.retrieval.providers.base import IntervalLimiter, ProviderError
from substantiate.retrieval.providers.govinfo import GovInfoProvider

FIXTURE = (
    Path(__file__).parent / "fixtures" / "law" / "govinfo_search_copyright_partial.json"
)
KEY = "fakekey0123456789abcdefghijklmn"  # not a real key; fixtures only


def _limiter() -> IntervalLimiter:
    return IntervalLimiter(0.0, clock=lambda: 0.0, sleep=lambda _: None)


def _client(
    body: bytes | None = None, status: int = 200
) -> tuple[httpx.Client, list[httpx.Request]]:
    seen: list[httpx.Request] = []
    payload = FIXTURE.read_bytes() if body is None else body

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(status, content=payload)

    return httpx.Client(transport=httpx.MockTransport(handler)), seen


def test_package_record_cites_package_and_details_link() -> None:
    client, _ = _client()
    results = GovInfoProvider(client, api_key=KEY, limiter=_limiter()).search(
        "copyright"
    )
    assert len(results) == 1
    record = results[0]
    assert record.url == "https://www.govinfo.gov/app/details/FR-2000-06-28"
    assert record.source_type is SourceType.OFFICIAL_DOCUMENTATION
    assert record.published_on == date(2026, 12, 2)
    assert record.record_text is not None
    assert "FR-2000-06-28, 00-16240" in record.record_text
    assert "Source: GPO govinfo" in record.record_text


def test_post_carries_key_in_query_and_query_in_json_body() -> None:
    client, seen = _client()
    GovInfoProvider(client, api_key=KEY, limiter=_limiter()).search("copyright rules")
    request = seen[0]
    assert request.method == "POST"
    assert request.url.params["api_key"] == KEY
    assert json.loads(request.content)["query"] == "copyright rules"


def test_error_message_never_contains_the_key() -> None:
    client, _ = _client(status=500)
    with pytest.raises(ProviderError, match="HTTP 500") as error:
        GovInfoProvider(client, api_key=KEY, limiter=_limiter()).search("copyright")
    assert KEY not in str(error.value)


def test_missing_key_is_rejected_at_construction() -> None:
    client, _ = _client()
    with pytest.raises(ValueError):
        GovInfoProvider(client, api_key="   ")


def test_blank_query_is_rejected() -> None:
    client, _ = _client()
    with pytest.raises(ValueError):
        GovInfoProvider(client, api_key=KEY, limiter=_limiter()).search(" ")
