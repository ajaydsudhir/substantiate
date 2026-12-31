"""BLS (task 8.12): curated series from a live-captured version 1 response.

Fixture captured 2026-12-31 (tests/retrieval/fixtures/packages/bls_cpi_v1.json).
"""

import json
from datetime import date
from pathlib import Path

import httpx
import pytest

from substantiate.domain.enums import SourceType
from substantiate.retrieval.providers.base import IntervalLimiter, ProviderError
from substantiate.retrieval.providers.bls import V1, V2, BlsProvider, topics_in

FIXTURE = Path(__file__).parent / "fixtures" / "packages" / "bls_cpi_v1.json"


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


def test_topic_words_pick_curated_series() -> None:
    assert [sid for sid, _ in topics_in("What is inflation and unemployment?")] == [
        "CUUR0000SA0",
        "LNS14000000",
    ]
    assert topics_in("weather in Boston") == []


def test_cpi_question_returns_latest_values_with_source() -> None:
    client, _ = _client()
    results = BlsProvider(
        client, limiter=_limiter(), today=lambda: date(2026, 12, 31)
    ).search("inflation")
    assert len(results) == 1
    record = results[0]
    assert record.source_type is SourceType.OFFICIAL_REPORT
    assert record.record_text is not None
    assert "BLS series CUUR0000SA0" in record.record_text
    assert "November 2026: 336.040" in record.record_text
    assert "Source: US Bureau of Labor Statistics" in record.record_text


def test_no_key_uses_version_one_without_a_key() -> None:
    client, seen = _client()
    BlsProvider(client, limiter=_limiter(), today=lambda: date(2026, 12, 31)).search(
        "cpi"
    )
    body = json.loads(seen[0].content)
    assert str(seen[0].url) == V1
    assert "registrationkey" not in body


def test_key_switches_to_version_two_and_sends_the_key_in_the_body() -> None:
    client, seen = _client()
    BlsProvider(
        client,
        registration_key="fakekey0123456789",
        limiter=_limiter(),
        today=lambda: date(2026, 12, 31),
    ).search("cpi")
    body = json.loads(seen[0].content)
    assert str(seen[0].url) == V2
    assert body["registrationkey"] == "fakekey0123456789"


def test_failed_bls_request_is_a_provider_error() -> None:
    failed = json.dumps(
        {"status": "REQUEST_NOT_PROCESSED", "message": ["limit"]}
    ).encode()
    client, _ = _client(body=failed)
    with pytest.raises(ProviderError, match="did not succeed"):
        BlsProvider(client, limiter=_limiter()).search("cpi")


def test_error_status_is_a_provider_error() -> None:
    client, _ = _client(status=500)
    with pytest.raises(ProviderError, match="HTTP 500"):
        BlsProvider(client, limiter=_limiter()).search("cpi")
