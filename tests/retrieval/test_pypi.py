"""PyPI (task 8.11): package metadata from a live-captured JSON API response.

Fixture captured 2026-12-31 (tests/retrieval/fixtures/packages/pypi_requests.json).
"""

from pathlib import Path

import httpx
import pytest

from substantiate.domain.enums import SourceType
from substantiate.retrieval.providers.base import IntervalLimiter, ProviderError
from substantiate.retrieval.providers.pypi import PyPIProvider, candidate_names

FIXTURE = Path(__file__).parent / "fixtures" / "packages" / "pypi_requests.json"


def _limiter() -> IntervalLimiter:
    return IntervalLimiter(0.0, clock=lambda: 0.0, sleep=lambda _: None)


def _client(
    *, missing: str | None = None, status: int = 200
) -> tuple[httpx.Client, list[str]]:
    seen: list[str] = []
    payload = FIXTURE.read_bytes()

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.url.path)
        if missing is not None and f"/{missing}/" in request.url.path:
            return httpx.Response(404, json={"message": "Not Found"})
        if status != 200:
            return httpx.Response(status, text="error")
        return httpx.Response(200, content=payload)

    return httpx.Client(transport=httpx.MockTransport(handler)), seen


def test_names_come_from_query_words_and_are_capped() -> None:
    assert candidate_names("Is requests safe? Also flask") == ["requests", "safe"]
    assert candidate_names("ab") == []


def test_query_without_package_words_makes_no_lookup() -> None:
    client, seen = _client()
    assert PyPIProvider(client, limiter=_limiter()).search("is requests safe") == []
    assert seen == []


def test_package_record_has_version_summary_and_licence() -> None:
    client, _ = _client()
    results = PyPIProvider(client, limiter=_limiter()).search("python package requests")
    assert len(results) == 1
    record = results[0]
    assert record.url == "https://pypi.org/project/requests/"
    assert record.source_type is SourceType.CODE_REPOSITORY
    assert record.record_text is not None
    assert "Licence in metadata: Apache-2.0" in record.record_text


def test_missing_package_is_skipped_not_an_error() -> None:
    client, seen = _client(missing="notapackage")
    results = PyPIProvider(client, limiter=_limiter()).search(
        "python package notapackage requests"
    )
    assert [r.origin for r in results] == ["pypi:requests"]
    assert len(seen) == 2


def test_error_status_is_a_provider_error() -> None:
    client, _ = _client(status=500)
    with pytest.raises(ProviderError, match="HTTP 500"):
        PyPIProvider(client, limiter=_limiter()).search("python package requests")


def test_blank_query_is_rejected() -> None:
    client, _ = _client()
    with pytest.raises(ValueError):
        PyPIProvider(client, limiter=_limiter()).search(" ")
