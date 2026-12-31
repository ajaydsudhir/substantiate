"""Brave Search API: web results, the alternative when no Tavily key is set (8.19).

Auth: the subscription token is sent in the `X-Subscription-Token` header, never in the
URL. Cost: each call is charged against the credit cap before it is sent, as Tavily's
is. Free plan: about 1 request per second (the interval below), NOT VERIFIED against the
current plan page here. Terms: Brave's API terms were NOT VERIFIED by reading the page
here; licence to be verified by the owner before public use.

Image search is not implemented: `search_images` returns no images, so the web-image
step stays empty while Brave is the search provider.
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
from substantiate.retrieval.providers.market import get_json

API = "https://api.search.brave.com/res/v1/web/search"
INTERVAL_S = 1.0
COST_PER_CALL = 1.0
MAX_RESULTS = 5


class BraveProvider:
    name = "brave"

    def __init__(
        self,
        client: httpx.Client,
        *,
        api_key: str,
        cap: CreditCap,
        limiter: IntervalLimiter | None = None,
    ) -> None:
        if not api_key.strip():
            raise ValueError("Brave needs an API key")
        self._client = client
        self._headers = {"X-Subscription-Token": api_key, "Accept": "application/json"}
        self._cap = cap
        self._limiter = limiter or IntervalLimiter(INTERVAL_S)

    def search(self, query: str) -> list[SearchResult]:
        self._cap.charge(COST_PER_CALL)
        body = get_json(
            self._client,
            self._limiter,
            API,
            {"q": query, "count": MAX_RESULTS},
            label="Brave Search",
            headers=self._headers,
        )
        return _parse(body)

    def search_images(self, query: str) -> list[WebImage]:
        return []


def _parse(body: Any) -> list[SearchResult]:
    if not isinstance(body, dict):
        raise ProviderError("Brave response is not an object")
    web = body.get("web")
    # A query with no hits may omit the "web" block; that is an empty answer, not an
    # error.
    items = web.get("results", []) if isinstance(web, dict) else []
    if not isinstance(items, list):
        raise ProviderError("Brave response has no results list")
    results: list[SearchResult] = []
    for item in items:
        if not isinstance(item, dict) or not isinstance(item.get("url"), str):
            continue
        url = item["url"]
        results.append(
            SearchResult(
                provider=BraveProvider.name,
                title=str(item.get("title") or url),
                url=url,
                origin=url,
                source_type=SourceType.OTHER,
                published_on=None,
                snippet=str(item.get("description") or "")[:500],
            )
        )
    return results
