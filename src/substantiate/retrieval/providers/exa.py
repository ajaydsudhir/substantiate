"""Exa search API: neural web search with page text.

It is the third web search option, used only when no Tavily or Brave key is set
(8.19).

Auth: the key is sent in the `x-api-key` header, never in the body or URL. Cost:
each call is charged against the credit cap before it is sent. Terms: Exa's terms
were NOT VERIFIED by reading the page here; licence to be verified by the owner
before public use.

Image search is not implemented: `search_images` returns no images.
"""

from typing import Any

import httpx

from substantiate.domain.enums import SourceType
from substantiate.retrieval.interfaces import SearchResult, WebImage
from substantiate.retrieval.providers.base import (
    CreditCap,
    IntervalLimiter,
    ProviderError,
)

API = "https://api.exa.ai/search"
INTERVAL_S = 1.0
COST_PER_CALL = 1.0
MAX_RESULTS = 5
MAX_CHARACTERS = 1000


class ExaProvider:
    name = "exa"

    def __init__(
        self,
        client: httpx.Client,
        *,
        api_key: str,
        cap: CreditCap,
        limiter: IntervalLimiter | None = None,
    ) -> None:
        if not api_key.strip():
            raise ValueError("Exa needs an API key")
        self._client = client
        self._headers = {"x-api-key": api_key, "Content-Type": "application/json"}
        self._cap = cap
        self._limiter = limiter or IntervalLimiter(INTERVAL_S)

    def search(self, query: str) -> list[SearchResult]:
        self._cap.charge(COST_PER_CALL)
        self._limiter.wait()
        body = {
            "query": query,
            "numResults": MAX_RESULTS,
            "contents": {"text": {"maxCharacters": MAX_CHARACTERS}},
        }
        response = self._client.post(API, json=body, headers=self._headers)
        if response.status_code >= 400:
            raise ProviderError(f"Exa returned HTTP {response.status_code}")
        try:
            return _parse(response.json())
        except ValueError:
            raise ProviderError("Exa response is not JSON") from None

    def search_images(self, query: str) -> list[WebImage]:
        return []


def _parse(body: Any) -> list[SearchResult]:
    if not isinstance(body, dict) or not isinstance(body.get("results"), list):
        raise ProviderError("Exa response has no results list")
    results: list[SearchResult] = []
    for item in body["results"]:
        if not isinstance(item, dict) or not isinstance(item.get("url"), str):
            continue
        url = item["url"]
        text = str(item.get("text") or "")
        results.append(
            SearchResult(
                provider=ExaProvider.name,
                title=str(item.get("title") or url),
                url=url,
                origin=url,
                source_type=SourceType.OTHER,
                published_on=None,
                snippet=text[:500],
            )
        )
    return results
