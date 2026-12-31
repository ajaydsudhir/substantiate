"""Education connectors (task 8.13): ERIC, Urban Institute, OpenStax.

Fixtures in tests/retrieval/fixtures/education/ are live captures (urban trimmed to 5
rows; its full state list is 668 rows). Tests use MockTransport, not the network.
"""

from datetime import date
from pathlib import Path

import httpx
import pytest

from substantiate.domain.enums import SourceType
from substantiate.retrieval.providers.base import IntervalLimiter, ProviderError
from substantiate.retrieval.providers.eric import EricProvider
from substantiate.retrieval.providers.openstax import OpenStaxProvider
from substantiate.retrieval.providers.urban_education import (
    UrbanEducationProvider,
    state_in,
)

FIXTURES = Path(__file__).parent / "fixtures" / "education"


def _limiter() -> IntervalLimiter:
    return IntervalLimiter(0.0, clock=lambda: 0.0, sleep=lambda _: None)


def _client(
    body: bytes, status: int = 200, seen: list[httpx.Request] | None = None
) -> httpx.Client:
    def handle(request: httpx.Request) -> httpx.Response:
        if seen is not None:
            seen.append(request)
        return httpx.Response(status, content=body)

    return httpx.Client(transport=httpx.MockTransport(handle))


# ERIC ----------------------------------------------------------------------------


def test_eric_record_is_bibliographic_with_id_link_and_copyright_note() -> None:
    body = (FIXTURES / "eric_search_reading.json").read_bytes()
    results = EricProvider(_client(body), limiter=_limiter()).search(
        "reading comprehension in school"
    )
    assert len(results) == 3
    first = results[0]
    assert first.origin.startswith("eric:EJ")
    assert first.url.startswith("https://eric.ed.gov/?id=EJ")
    assert first.source_type is SourceType.PEER_REVIEWED_PAPER
    assert first.record_text is not None
    assert "Bibliographic record only" in first.record_text


def test_eric_is_skipped_without_an_education_word() -> None:
    seen: list[httpx.Request] = []
    body = (FIXTURES / "eric_search_reading.json").read_bytes()
    assert (
        EricProvider(_client(body, seen=seen), limiter=_limiter()).search(
            "aspirin dosage"
        )
        == []
    )
    assert seen == []


def test_eric_unexpected_shape_is_a_provider_error() -> None:
    with pytest.raises(ProviderError, match="no response object"):
        EricProvider(_client(b"{}"), limiter=_limiter()).search("school reading")


# Urban Institute ------------------------------------------------------------------


def test_urban_matches_named_institution_in_the_named_state() -> None:
    seen: list[httpx.Request] = []
    body = (FIXTURES / "urban_ipeds_ca_2024_trimmed.json").read_bytes()
    provider = UrbanEducationProvider(
        _client(body, seen=seen), today=date(2026, 12, 31), limiter=_limiter()
    )
    results = provider.search("Stanford university in California")
    assert len(results) == 1
    assert results[0].title == "Stanford University (IPEDS 2024)"
    assert results[0].origin == "urban_ipeds:243744:2024"
    url = seen[0].url
    assert url.path == "/api/v1/college-university/ipeds/directory/2024/"
    assert url.params["fips"] == "6"
    assert url.params["per_page"] == "1000"


def test_urban_needs_a_known_state_and_a_school_word() -> None:
    seen: list[httpx.Request] = []
    body = (FIXTURES / "urban_ipeds_ca_2024_trimmed.json").read_bytes()
    provider = UrbanEducationProvider(_client(body, seen=seen), limiter=_limiter())
    assert provider.search("Stanford in California") == []  # no school word
    assert provider.search("university in France") == []  # no known state
    assert seen == []


def test_urban_state_lookup_is_case_insensitive() -> None:
    assert state_in("Colleges in NEW YORK") == 36
    assert state_in("colleges in texas") == 48


def test_urban_unexpected_shape_is_a_provider_error() -> None:
    provider = UrbanEducationProvider(_client(b"{}"), limiter=_limiter())
    with pytest.raises(ProviderError, match="no results list"):
        provider.search("Stanford university in California")


# OpenStax -------------------------------------------------------------------------


def test_openstax_record_cites_book_page_and_licence_variation() -> None:
    body = (FIXTURES / "openstax_biology.json").read_bytes()
    results = OpenStaxProvider(_client(body), limiter=_limiter()).search(
        "openstax biology textbook"
    )
    assert results[0].title == "Biology"
    assert results[0].url == "https://openstax.org/details/books/biology"
    assert results[0].record_text is not None
    assert "Licence varies by book" in results[0].record_text


def test_openstax_is_skipped_without_a_textbook_word() -> None:
    seen: list[httpx.Request] = []
    body = (FIXTURES / "openstax_biology.json").read_bytes()
    assert (
        OpenStaxProvider(_client(body, seen=seen), limiter=_limiter()).search(
            "biology cells"
        )
        == []
    )
    assert seen == []


def test_openstax_rejects_links_off_the_openstax_domain() -> None:
    body = (
        b'{"items":[{"title":"X","meta":{"html_url":"https://evil.example/x",'
        b'"slug":"x"}}]}'
    )
    assert (
        OpenStaxProvider(_client(body), limiter=_limiter()).search("openstax textbook")
        == []
    )
