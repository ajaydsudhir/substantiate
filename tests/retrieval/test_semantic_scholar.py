import httpx
import pytest

from substantiate.domain.enums import SourceType
from substantiate.domain.independence import lineage_key
from substantiate.retrieval.providers.base import IntervalLimiter, ProviderError
from substantiate.retrieval.providers.semantic_scholar import SemanticScholarProvider

BODY = {
    "total": 2,
    "offset": 0,
    "data": [
        {
            "paperId": "abc",
            "title": "Verifying   claims\nat scale",
            "url": "https://www.semanticscholar.org/paper/abc",
            "abstract": "We verify claims.",
            "year": 2024,
            "publicationDate": "2024-03-05",
            "externalIds": {"DOI": "10.1000/xyz123", "ArXiv": "2403.00001"},
            "publicationTypes": ["JournalArticle"],
        },
        {
            "paperId": "def",
            "title": "Preprint only",
            "url": "https://www.semanticscholar.org/paper/def",
            "abstract": None,
            "publicationDate": None,
            "externalIds": {"ArXiv": "2101.99999"},
            "publicationTypes": None,
        },
    ],
}


def _provider(
    handler: httpx.MockTransport, *, api_key: str | None = None
) -> SemanticScholarProvider:
    return SemanticScholarProvider(
        httpx.Client(transport=handler),
        api_key=api_key,
        limiter=IntervalLimiter(0.0),
    )


def test_maps_fields_to_search_results() -> None:
    provider = _provider(httpx.MockTransport(lambda r: httpx.Response(200, json=BODY)))

    first, second = provider.search("claim verification")

    assert first.title == "Verifying claims at scale"
    assert first.origin == "10.1000/xyz123"
    assert first.source_type is SourceType.PEER_REVIEWED_PAPER
    assert first.published_on is not None
    assert first.published_on.isoformat() == "2024-03-05"
    assert first.snippet == "We verify claims."
    assert second.origin == "arxiv:2101.99999"
    assert second.source_type is SourceType.PREPRINT
    assert second.published_on is None
    assert second.snippet == ""


def test_arxiv_doi_maps_to_the_same_lineage_as_the_arxiv_id() -> None:
    body = {
        "data": [{"title": "T", "externalIds": {"DOI": "10.48550/arXiv.2403.00001"}}]
    }
    provider = _provider(httpx.MockTransport(lambda r: httpx.Response(200, json=body)))

    (result,) = provider.search("q")

    assert result.origin == "arxiv:2403.00001"
    assert lineage_key(result.origin) == lineage_key("https://arxiv.org/abs/2403.00001")


def test_key_is_sent_as_header_when_given() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"data": []})

    _provider(httpx.MockTransport(handler), api_key="s2-test-key").search("q")
    _provider(httpx.MockTransport(handler)).search("q")

    assert seen[0].headers["x-api-key"] == "s2-test-key"
    assert "x-api-key" not in seen[1].headers
    assert seen[0].url.params["fields"].startswith("title,")


def test_rate_limit_error_propagates() -> None:
    provider = _provider(httpx.MockTransport(lambda r: httpx.Response(429)))

    with pytest.raises(httpx.HTTPStatusError):
        provider.search("q")


def test_missing_data_list_is_a_provider_error() -> None:
    provider = _provider(httpx.MockTransport(lambda r: httpx.Response(200, json={})))

    with pytest.raises(ProviderError, match="no data list"):
        provider.search("q")


def test_blank_query_is_rejected() -> None:
    provider = _provider(httpx.MockTransport(lambda r: httpx.Response(500)))

    with pytest.raises(ValueError, match="must not be blank"):
        provider.search("  ")
