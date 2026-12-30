"""OpenAlex works search (`GET /works?search=`).

A search costs 10 credits (spike 38). The key is sent as the `api_key` query
parameter, the only form OpenAlex accepts. A URL that carries the key can end up
in an exception message, so HTTP errors are re-raised without the URL.

The daily budget is read from `X-RateLimit-Remaining` on every response. When
less than one search remains, no request is sent. Per-investigation spending is
limited by a `CreditCap`, as for Tavily.
"""

from datetime import date
from typing import Any

import httpx

from substantiate.domain.enums import SourceType
from substantiate.retrieval.interfaces import SearchResult
from substantiate.retrieval.providers.base import (
    CreditCap,
    IntervalLimiter,
    ProviderError,
    canonical_origin,
)

OPENALEX_URL = "https://api.openalex.org/works"
SEARCH_CREDITS = 10.0
MIN_INTERVAL_S = 0.1  # 10 requests a second, the keyless limit
# Root-level fields only: OpenAlex rejects nested selects such as open_access.is_oa.
_SELECT = (
    "id,doi,display_name,publication_date,type,primary_location,cited_by_count,"
    "best_oa_location,abstract_inverted_index"
)


class OpenAlexProvider:
    name = "openalex"

    def __init__(
        self,
        client: httpx.Client,
        *,
        cap: CreditCap,
        api_key: str | None = None,
        max_results: int = 5,
        limiter: IntervalLimiter | None = None,
    ) -> None:
        if max_results < 1:
            raise ValueError("max_results must be at least 1")
        self._client = client
        self._cap = cap
        self._api_key = api_key
        self._max_results = max_results
        self._limiter = limiter or IntervalLimiter(MIN_INTERVAL_S)
        self.daily_remaining: float | None = None

    def search(self, query: str) -> list[SearchResult]:
        if not query.strip():
            raise ValueError("query must not be blank")
        if self.daily_remaining is not None and self.daily_remaining < SEARCH_CREDITS:
            raise ProviderError("OpenAlex daily budget is spent for this key")
        self._cap.charge(SEARCH_CREDITS)
        params: dict[str, str | int] = {
            "search": query,
            "per_page": self._max_results,
            "select": _SELECT,
        }
        if self._api_key:
            params["api_key"] = self._api_key
        self._limiter.wait()
        try:
            response = self._client.get(OPENALEX_URL, params=params)
        except httpx.HTTPError as error:
            raise ProviderError(
                f"OpenAlex request failed: {type(error).__name__}"
            ) from None
        self._record_budget(response)
        if response.status_code >= 400:
            raise ProviderError(f"OpenAlex returned HTTP {response.status_code}")
        body = response.json()
        if not isinstance(body, dict) or not isinstance(body.get("results"), list):
            raise ProviderError("OpenAlex response has no results list")
        return [_result(item) for item in body["results"]]

    def _record_budget(self, response: httpx.Response) -> None:
        value = response.headers.get("X-RateLimit-Remaining")
        if value is not None:
            try:
                self.daily_remaining = float(value)
            except ValueError:
                raise ProviderError("OpenAlex budget header is not a number") from None


def _result(item: dict[str, Any]) -> SearchResult:
    title = item.get("display_name")
    if not isinstance(title, str) or not title:
        raise ProviderError("OpenAlex work has no title")
    location = item.get("primary_location") or {}
    doi = item.get("doi")
    url = location.get("landing_page_url") or doi or item.get("id") or ""
    if not url:
        raise ProviderError("OpenAlex work has no identifier")
    return SearchResult(
        provider="openalex",
        title=" ".join(title.split()),
        url=str(url),
        origin=canonical_origin(str(doi or item.get("id"))),
        source_type=_source_type(item.get("type")),
        published_on=_date(item.get("publication_date")),
        snippet=_abstract(item.get("abstract_inverted_index")),
        full_text_url=_pdf_url(item.get("best_oa_location")),
    )


def _abstract(index: object) -> str:
    """Rebuild the abstract from OpenAlex's inverted index: word -> positions."""
    if not isinstance(index, dict) or not index:
        return ""
    words = sorted(
        (position, word)
        for word, positions in index.items()
        if isinstance(positions, list)
        for position in positions
        if isinstance(position, int)
    )
    return " ".join(word for _, word in words)


def _pdf_url(location: object) -> str | None:
    if not isinstance(location, dict):
        return None
    url = location.get("pdf_url")
    return url if isinstance(url, str) and url.startswith("https://") else None


def _source_type(kind: object) -> SourceType:
    if kind == "preprint":
        return SourceType.PREPRINT
    if kind in {"article", "proceedings-article"}:
        return SourceType.PEER_REVIEWED_PAPER
    return SourceType.OTHER


def _date(value: object) -> date | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None
