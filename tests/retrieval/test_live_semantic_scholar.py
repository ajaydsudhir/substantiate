import os

import httpx
import pytest

from substantiate.retrieval.providers.semantic_scholar import SemanticScholarProvider


@pytest.mark.live
def test_paper_search_returns_papers() -> None:
    """One request to the public API.

    Without a key the shared pool often refuses with 429. That is skipped, with
    the reason shown, rather than counted as a parser failure. Set
    SEMANTIC_SCHOLAR_API_KEY to test the keyed path.
    """
    keyed = bool(os.environ.get("SEMANTIC_SCHOLAR_API_KEY"))
    with httpx.Client(timeout=30.0) as client:
        try:
            results = SemanticScholarProvider(
                client,
                api_key=os.environ.get("SEMANTIC_SCHOLAR_API_KEY") or None,
                max_results=3,
            ).search("retrieval augmented generation")
        except httpx.HTTPStatusError as error:
            if error.response.status_code == 429 and not keyed:
                pytest.skip("Semantic Scholar refused with 429 (shared no-key pool)")
            raise

    assert results
    assert all(result.title for result in results)
