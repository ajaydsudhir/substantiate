"""npm (task 8.11): package records from a live-captured search response.

Fixture captured 2026-12-31
(tests/retrieval/fixtures/packages/npm_search_requests.json).
"""

from datetime import date
from pathlib import Path

import httpx
import pytest

from substantiate.domain.enums import SourceType
from substantiate.retrieval.providers.base import IntervalLimiter, ProviderError
from substantiate.retrieval.providers.npm import NpmProvider

FIXTURE = Path(__file__).parent / "fixtures" / "packages" / "npm_search_requests.json"


def _limiter() -> IntervalLimiter:
    return IntervalLimiter(0.0, clock=lambda: 0.0, sleep=lambda _: None)


def _client(body: bytes | None = None, status: int = 200) -> httpx.Client:
    payload = FIXTURE.read_bytes() if body is None else body
    return httpx.Client(
        transport=httpx.MockTransport(lambda _: httpx.Response(status, content=payload))
    )


def test_package_record_has_name_version_description_and_date() -> None:
    results = NpmProvider(_client(), limiter=_limiter()).search("requests")
    first = results[0]
    assert first.title.startswith("npm: requests ")
    assert first.url == "https://www.npmjs.com/package/requests"
    assert first.source_type is SourceType.CODE_REPOSITORY
    assert isinstance(first.published_on, date)
    assert first.record_text is not None
    assert "Source: npm registry" in first.record_text


def test_error_status_is_a_provider_error() -> None:
    with pytest.raises(ProviderError, match="HTTP 503"):
        NpmProvider(_client(status=503), limiter=_limiter()).search("requests")


def test_unexpected_shape_is_a_provider_error() -> None:
    with pytest.raises(ProviderError, match="no objects list"):
        NpmProvider(_client(b"{}"), limiter=_limiter()).search("requests")


def test_blank_query_is_rejected() -> None:
    with pytest.raises(ValueError):
        NpmProvider(_client(), limiter=_limiter()).search(" ")
