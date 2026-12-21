import os

import httpx
import pytest

from substantiate.retrieval.providers.base import CreditCap
from substantiate.retrieval.providers.openalex import OpenAlexProvider


@pytest.mark.live
def test_works_search_returns_results_and_reports_budget() -> None:
    """One search: 10 credits of the daily budget (free, keyless = 1,000 a day)."""
    cap = CreditCap(10)
    with httpx.Client(timeout=30.0) as client:
        provider = OpenAlexProvider(
            client,
            cap=cap,
            api_key=os.environ.get("OPENALEX_API_KEY") or None,
            max_results=3,
        )
        results = provider.search("retrieval augmented generation")

    assert results
    assert provider.daily_remaining is not None
    assert all(result.title for result in results)
