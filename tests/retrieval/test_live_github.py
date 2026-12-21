import httpx
import pytest

from substantiate.retrieval.providers.github import GitHubProvider


@pytest.mark.live
def test_repository_search_and_readme_on_a_public_repository() -> None:
    """Unauthenticated: 60 requests an hour per IP. Three requests in this test."""
    with httpx.Client(timeout=30.0) as client:
        provider = GitHubProvider(client, max_results=2)
        results = provider.search("sentence-transformers embeddings")
        readme = provider.readme("huggingface", "transformers")

    assert results
    assert all(result.origin.startswith("https://github.com/") for result in results)
    assert readme is not None and "transformers" in readme.lower()
