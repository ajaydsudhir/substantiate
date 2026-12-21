from datetime import date

import httpx
import pytest

from substantiate.domain.enums import SourceType
from substantiate.domain.independence import lineage_key
from substantiate.retrieval.providers.base import IntervalLimiter, ProviderError
from substantiate.retrieval.providers.crossref import CrossrefProvider

WORKS = {
    "message": {
        "items": [
            {
                "DOI": "10.1000/Paper.1",
                "URL": "https://doi.org/10.1000/Paper.1",
                "title": ["Claim   checking at scale"],
                "type": "journal-article",
                "issued": {"date-parts": [[2021, 3]]},
            },
            {
                "DOI": "10.1000/preprint.2",
                "title": ["A preprint"],
                "type": "posted-content",
                "issued": {"date-parts": [[2020]]},
            },
            {"DOI": "10.1000/no-title", "title": [], "type": "journal-article"},
            {"title": ["No DOI here"], "type": "journal-article"},
        ]
    }
}

RECORD = {
    "message": {
        "DOI": "10.1000/paper.1",
        "URL": "https://doi.org/10.1000/paper.1",
        "title": ["Claim checking at scale"],
        "type": "journal-article",
        "issued": {"date-parts": [[2021, 3, 14]]},
        "relation": {
            "has-preprint": [{"id-type": "doi", "id": "10.48550/arXiv.2101.00001"}],
            "cites": [{"id-type": "doi", "id": "10.1000/ignored"}],
        },
    }
}


def _provider(
    handler: httpx.MockTransport, *, mailto: str | None = None
) -> CrossrefProvider:
    return CrossrefProvider(
        httpx.Client(transport=handler),
        mailto=mailto,
        limiter=IntervalLimiter(0.0),
    )


def test_search_maps_items_and_skips_ones_that_cannot_be_cited() -> None:
    provider = _provider(httpx.MockTransport(lambda r: httpx.Response(200, json=WORKS)))

    first, second = provider.search("claim checking")

    assert first.title == "Claim checking at scale"
    assert first.origin == "10.1000/Paper.1"
    assert first.source_type is SourceType.PEER_REVIEWED_PAPER
    assert first.published_on == date(2021, 3, 1)
    assert second.source_type is SourceType.PREPRINT
    assert second.published_on == date(2020, 1, 1)
    assert len(provider.search("claim checking")) == 2


def test_doi_forms_share_a_lineage_key() -> None:
    provider = _provider(httpx.MockTransport(lambda r: httpx.Response(200, json=WORKS)))

    (first, _) = provider.search("q")

    assert lineage_key(first.origin) == lineage_key("https://doi.org/10.1000/paper.1")


def test_lookup_returns_the_record_and_its_version_links() -> None:
    provider = _provider(
        httpx.MockTransport(lambda r: httpx.Response(200, json=RECORD))
    )

    record = provider.lookup_doi("10.1000/paper.1")

    assert record is not None
    assert record.result.title == "Claim checking at scale"
    assert record.issued == date(2021, 3, 14)
    # Only version relations are returned; "cites" is not a version.
    assert record.related_dois == ("10.48550/arXiv.2101.00001",)


def test_unknown_doi_is_none_not_an_error() -> None:
    provider = _provider(httpx.MockTransport(lambda r: httpx.Response(404)))

    assert provider.lookup_doi("10.9999/none") is None


def test_mailto_is_sent_only_when_configured() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json=WORKS)

    _provider(httpx.MockTransport(handler), mailto="ops@example.org").search("q")
    _provider(httpx.MockTransport(handler)).search("q")

    assert seen[0].url.params["mailto"] == "ops@example.org"
    assert "mailto" not in seen[1].url.params


def test_body_without_message_is_a_provider_error() -> None:
    provider = _provider(httpx.MockTransport(lambda r: httpx.Response(200, json={})))

    with pytest.raises(ProviderError, match="no message object"):
        provider.search("q")


def test_blank_inputs_are_rejected() -> None:
    provider = _provider(httpx.MockTransport(lambda r: httpx.Response(500)))

    with pytest.raises(ValueError):
        provider.search(" ")
    with pytest.raises(ValueError):
        provider.lookup_doi(" ")
