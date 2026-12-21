import os

import httpx
import pytest

from substantiate.retrieval.providers.base import CreditCap
from substantiate.retrieval.providers.tavily import TavilyProvider


@pytest.mark.live
def test_one_basic_search_returns_parsable_results() -> None:
    """Spends one basic credit (spike 38). Run only with TAVILY_API_KEY set."""
    key = os.environ.get("TAVILY_API_KEY")
    if not key:
        pytest.skip("TAVILY_API_KEY not set")
    cap = CreditCap(1)
    with httpx.Client(timeout=60.0) as client:
        provider = TavilyProvider(client, api_key=key, cap=cap, max_results=2)
        results = provider.search("Qwen3 embedding model")

    assert cap.spent == 1
    assert results
    assert all(result.url.startswith("http") for result in results)
