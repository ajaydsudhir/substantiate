"""Tavily web search (REST, `POST /search`), the last provider tried (ADR 0005 context).

Credits per call follow spike 38: basic search 1 credit, advanced 2. The cap is
checked before each request. Results are web pages, so they carry the OTHER
source type here; tiering assigns the credibility later.
"""

from typing import Any

import httpx

from substantiate.domain.enums import SourceType
from substantiate.retrieval.interfaces import SearchResult, WebImage
from substantiate.retrieval.providers.base import CreditCap, ProviderError

TAVILY_BASE_URL = "https://api.tavily.com"
CREDITS_PER_CALL = {"basic": 1.0, "advanced": 2.0}


class TavilyProvider:
    name = "tavily"

    def __init__(
        self,
        client: httpx.Client,
        *,
        api_key: str,
        cap: CreditCap,
        search_depth: str = "basic",
        max_results: int = 5,
        base_url: str = TAVILY_BASE_URL,
    ) -> None:
        if search_depth not in CREDITS_PER_CALL:
            raise ValueError(f"search_depth must be one of {sorted(CREDITS_PER_CALL)}")
        if max_results < 1:
            raise ValueError("max_results must be at least 1")
        self._client = client
        self._api_key = api_key
        self._cap = cap
        self._search_depth = search_depth
        self._max_results = max_results
        self._base_url = base_url.rstrip("/")

    def search(self, query: str) -> list[SearchResult]:
        return _parse(self._post(query, include_images=False))

    def search_images(self, query: str) -> list[WebImage]:
        """Images on the pages of the results. Tavily prices a request by search depth
        only (docs, api-credits), so asking for images adds no credit."""
        return _parse_images(self._post(query, include_images=True))

    def _post(self, query: str, *, include_images: bool) -> Any:
        self._cap.charge(CREDITS_PER_CALL[self._search_depth])
        body: dict[str, Any] = {
            "query": query,
            "search_depth": self._search_depth,
            "max_results": self._max_results,
        }
        if include_images:
            body["include_images"] = True
        response = self._client.post(
            f"{self._base_url}/search",
            json=body,
            # The key is sent as a header only. It is not part of the request
            # body or URL, so the replay cache never stores it.
            headers={"Authorization": f"Bearer {self._api_key}"},
        )
        response.raise_for_status()
        return response.json()


def _parse_images(body: Any) -> list[WebImage]:
    results = _results_of(body)
    images: list[WebImage] = []
    for item in results:
        page_url = item.get("url")
        for image in item.get("images") or []:
            # An entry without a URL is skipped: it cannot be fetched.
            if not isinstance(image, dict) or not isinstance(image.get("url"), str):
                continue
            if not isinstance(page_url, str):
                continue
            images.append(
                WebImage(
                    url=image["url"],
                    description=str(image.get("description") or ""),
                    page_url=page_url,
                )
            )
    return images


def _results_of(body: Any) -> list[dict[str, Any]]:
    if not isinstance(body, dict) or not isinstance(body.get("results"), list):
        raise ProviderError("Tavily response has no results list")
    return [item for item in body["results"] if isinstance(item, dict)]


def _parse(body: Any) -> list[SearchResult]:
    if not isinstance(body, dict) or not isinstance(body.get("results"), list):
        raise ProviderError("Tavily response has no results list")
    results: list[SearchResult] = []
    for item in body["results"]:
        try:
            url = str(item["url"])
            results.append(
                SearchResult(
                    provider="tavily",
                    title=str(item["title"]),
                    url=url,
                    origin=url,
                    source_type=SourceType.OTHER,
                    published_on=None,
                    snippet=str(item.get("content", "")),
                )
            )
        except KeyError as missing:
            raise ProviderError(f"Tavily result lacks field {missing}") from missing
    return results
