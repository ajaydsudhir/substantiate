"""Polygon (now Massive): previous-day bar, used as the latest price of a ticker.

Needs an API key, sent as the `apiKey` parameter. Without a key the provider is
disabled: it makes no request and returns nothing.

The free plan allows 5 requests a minute, so calls are spaced 12 seconds apart.
Terms: the individual terms (massive.com/individuals-terms-of-service) cover personal
use. Business use is covered by separate terms, which this project has not accepted.
"""

from datetime import UTC, datetime
from typing import Any

import httpx

from substantiate.retrieval.interfaces import SearchResult
from substantiate.retrieval.providers.base import IntervalLimiter, ProviderError
from substantiate.retrieval.providers.market import (
    Quote,
    get_json,
    normalise_key,
    number,
    search_quotes,
)

URL = "https://api.polygon.io/v2/aggs/ticker/{symbol}/prev"
PAGE_URL = "https://massive.com/docs/rest/stocks/aggregates/previous-day-bar"
INTERVAL_S = 12.0


class PolygonProvider:
    name = "polygon"

    def __init__(
        self,
        client: httpx.Client,
        *,
        api_key: str | None,
        max_results: int = 3,
        limiter: IntervalLimiter | None = None,
    ) -> None:
        if max_results < 1:
            raise ValueError("max_results must be at least 1")
        self._client = client
        self._key = normalise_key(api_key)
        self._max_results = max_results
        self._limiter = limiter or IntervalLimiter(INTERVAL_S)

    @property
    def enabled(self) -> bool:
        return self._key is not None

    def search(self, query: str) -> list[SearchResult]:
        return search_quotes(
            query, self._quote, enabled=self.enabled, limit=self._max_results
        )

    def _quote(self, symbol: str) -> Quote | None:
        body = get_json(
            self._client,
            self._limiter,
            URL.format(symbol=symbol),
            {"adjusted": "true", "apiKey": self._key},
            label="Polygon",
        )
        return _parse(body, symbol)


def _parse(body: Any, symbol: str) -> Quote | None:
    if not isinstance(body, dict):
        raise ProviderError("Polygon response is not a JSON object")
    rows = body.get("results")
    if not isinstance(rows, list):
        raise ProviderError("Polygon response has no results list")
    if not rows or not isinstance(rows[0], dict):
        return None
    row = rows[0]
    price = number(row.get("c"))
    stamp = number(row.get("t"))
    if price is None:
        return None
    as_of = (
        datetime.fromtimestamp(stamp / 1000, UTC).date() if stamp is not None else None
    )
    return Quote(
        provider=PolygonProvider.name,
        symbol=symbol,
        price=price,
        as_of=as_of,
        url=PAGE_URL,
    )
