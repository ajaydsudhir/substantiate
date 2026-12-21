import httpx
import pytest

from substantiate.retrieval.providers.crossref import CrossrefProvider


@pytest.mark.live
def test_query_and_doi_lookup_against_the_public_api() -> None:
    """Two free requests to the public pool (one a second)."""
    with httpx.Client(timeout=30.0) as client:
        provider = CrossrefProvider(client, max_results=2)
        results = provider.search("retrieval augmented generation")
        # arXiv DOIs are registered with DataCite, so Crossref returns 404 for them.
        record = provider.lookup_doi("10.1038/nature14539")

    assert results
    assert all(result.origin for result in results)
    assert record is not None
    assert "deep learning" in record.result.title.lower()
