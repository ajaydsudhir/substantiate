import httpx
import pytest

from substantiate.retrieval.providers.arxiv import ArxivProvider


@pytest.mark.live
def test_keyword_search_returns_arxiv_papers() -> None:
    """One request to the public arXiv API (free)."""
    with httpx.Client(
        timeout=30.0, headers={"User-Agent": "substantiate-tests"}
    ) as client:
        results = ArxivProvider(client, max_results=3).search(
            "retrieval augmented generation"
        )

    assert results
    assert all(result.origin.startswith("arxiv:") for result in results)
    assert all(result.published_on is not None for result in results)
