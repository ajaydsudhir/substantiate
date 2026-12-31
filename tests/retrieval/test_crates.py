"""crates.io (task 8.11): crate records from a live-captured search response.

Fixture captured 2026-12-31
(tests/retrieval/fixtures/packages/crates_search_serde.json).
"""

from datetime import date
from pathlib import Path

import httpx
import pytest

from substantiate.domain.enums import SourceType
from substantiate.retrieval.providers.base import IntervalLimiter, ProviderError
from substantiate.retrieval.providers.crates import USER_AGENT, CratesProvider

FIXTURE = Path(__file__).parent / "fixtures" / "packages" / "crates_search_serde.json"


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


def test_crate_record_has_name_version_description_and_date() -> None:
    results = CratesProvider(_client(), limiter=_limiter()).search("rust serde")
    first = results[0]
    assert first.title == "crates.io: serde 1.0.230"
    assert first.url == "https://crates.io/crates/serde"
    assert first.source_type is SourceType.CODE_REPOSITORY
    assert first.published_on == date(2026, 12, 8)
    assert first.record_text is not None
    assert "Source: crates.io" in first.record_text


def test_search_is_skipped_without_a_rust_or_crate_word() -> None:
    seen: list[httpx.Request] = []
    results = CratesProvider(_client(seen=seen), limiter=_limiter()).search(
        "serde json"
    )
    assert results == []
    assert seen == []


def test_trigger_words_are_removed_from_the_search_term() -> None:
    seen: list[httpx.Request] = []
    CratesProvider(_client(seen=seen), limiter=_limiter()).search("rust async runtime")
    assert seen[0].url.params["q"] == "async runtime"
    assert seen[0].url.params["per_page"] == "3"


def test_user_agent_identifies_the_application() -> None:
    seen: list[httpx.Request] = []
    CratesProvider(_client(seen=seen), limiter=_limiter()).search("rust serde")
    assert seen[0].headers["User-Agent"] == USER_AGENT
    assert "@" in USER_AGENT


def test_error_status_is_a_provider_error() -> None:
    with pytest.raises(ProviderError, match="HTTP 429"):
        CratesProvider(_client(status=429), limiter=_limiter()).search("rust serde")


def test_unexpected_shape_is_a_provider_error() -> None:
    with pytest.raises(ProviderError, match="no crates list"):
        CratesProvider(_client(b"{}"), limiter=_limiter()).search("rust serde")
