"""MedlinePlus (task 8.7): consumer health topics from a live-captured search response.

Fixture captured 2026-12-31 (tests/retrieval/fixtures/health/medlineplus_aspirin.xml).
"""

from pathlib import Path

import httpx
import pytest

from substantiate.domain.enums import SourceType
from substantiate.retrieval.providers.base import IntervalLimiter, ProviderError
from substantiate.retrieval.providers.medlineplus import MedlinePlusProvider

FIXTURE = Path(__file__).parent / "fixtures" / "health" / "medlineplus_aspirin.xml"


def _limiter() -> IntervalLimiter:
    return IntervalLimiter(0.0, clock=lambda: 0.0, sleep=lambda _: None)


def _client(body: bytes) -> httpx.Client:
    return httpx.Client(
        transport=httpx.MockTransport(lambda _: httpx.Response(200, content=body))
    )


def test_each_topic_is_a_cited_record_with_plain_text() -> None:
    client = _client(FIXTURE.read_bytes())
    results = MedlinePlusProvider(client, limiter=_limiter()).search("aspirin")
    first = results[0]
    assert first.title == "MedlinePlus: Blood Thinners"
    assert first.url == "https://medlineplus.gov/bloodthinners.html"
    assert first.source_type is SourceType.OFFICIAL_DOCUMENTATION
    assert first.record_text is not None
    assert "Blood thinners are medicines that prevent blood clots" in first.record_text
    assert "Source: MedlinePlus.gov (National Library of Medicine)" in first.record_text
    assert "<p>" not in first.record_text and "&lt;" not in first.record_text


def test_topics_off_medlineplus_are_dropped() -> None:
    body = (
        b'<?xml version="1.0"?><nlmSearchResult><list>'
        b'<document url="https://evil.example/x">'
        b'<content name="title">Foreign</content></document>'
        b'<document url="https://medlineplus.gov/ok.html">'
        b'<content name="title">Kept</content>'
        b'<content name="FullSummary">Text</content></document>'
        b"</list></nlmSearchResult>"
    )
    results = MedlinePlusProvider(_client(body), limiter=_limiter()).search("x")
    assert [r.title for r in results] == ["MedlinePlus: Kept"]


def test_malformed_xml_is_a_provider_error() -> None:
    with pytest.raises(ProviderError, match="not XML"):
        MedlinePlusProvider(_client(b"<nlmSearchResult>"), limiter=_limiter()).search(
            "aspirin"
        )


def test_blank_query_is_rejected() -> None:
    with pytest.raises(ValueError):
        MedlinePlusProvider(_client(b""), limiter=_limiter()).search("  ")
