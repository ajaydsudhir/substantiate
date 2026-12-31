"""eCFR (task 8.9): CFR section records from a live-captured search response.

Fixture captured 2026-12-31 (tests/retrieval/fixtures/law/ecfr_search_aspirin.json).
"""

from pathlib import Path

import httpx
import pytest

from substantiate.domain.enums import SourceType
from substantiate.retrieval.providers.base import IntervalLimiter, ProviderError
from substantiate.retrieval.providers.ecfr import EcfrProvider

FIXTURE = Path(__file__).parent / "fixtures" / "law" / "ecfr_search_aspirin.json"


def _limiter() -> IntervalLimiter:
    return IntervalLimiter(0.0, clock=lambda: 0.0, sleep=lambda _: None)


def _client(body: bytes | None = None, status: int = 200) -> httpx.Client:
    payload = FIXTURE.read_bytes() if body is None else body
    return httpx.Client(
        transport=httpx.MockTransport(lambda _: httpx.Response(status, content=payload))
    )


def test_section_record_has_cfr_citation_and_plain_excerpt() -> None:
    results = EcfrProvider(_client(), limiter=_limiter()).search("aspirin")
    first = results[0]
    assert first.title == "21 CFR 520.1409"
    assert first.source_type is SourceType.OFFICIAL_DOCUMENTATION
    assert first.record_text is not None
    assert "aspirin" in first.record_text
    assert "<strong>" not in first.record_text
    assert "not an official legal edition of the CFR" in first.record_text


def test_error_status_is_a_provider_error() -> None:
    with pytest.raises(ProviderError, match="HTTP 500"):
        EcfrProvider(_client(status=500), limiter=_limiter()).search("aspirin")


def test_missing_results_list_is_a_provider_error() -> None:
    with pytest.raises(ProviderError, match="no results list"):
        EcfrProvider(_client(b'{"meta": {}}'), limiter=_limiter()).search("aspirin")


def test_blank_query_is_rejected() -> None:
    with pytest.raises(ValueError):
        EcfrProvider(_client(), limiter=_limiter()).search("  ")
