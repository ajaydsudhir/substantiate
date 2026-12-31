"""Alpha Vantage: latest price of a ticker (GLOBAL_QUOTE).

Needs an API key, sent as the `apikey` parameter. Without a key the provider is
disabled: it makes no request and returns nothing.

Limits arrive as HTTP 200 with a `Note` or `Information` field, not as an HTTP error.
Those are raised as ProviderError. The free key is for personal, non-commercial
research (terms: alphavantage.co/terms_of_service, checked 2026-12-31).
"""

from typing import Any

import httpx

from substantiate.retrieval.interfaces import SearchResult
from substantiate.retrieval.providers.base import IntervalLimiter, ProviderError
from substantiate.retrieval.providers.market import (
    Quote,
    day,
    get_json,
    normalise_key,
    number,
    search_quotes,
)

URL = "https://www.alphavantage.co/query"
DOCS_URL = "https://www.alphavantage.co/documentation/"
# Free keys allow 5 requests a minute; one call per 12 seconds stays under it.
INTERVAL_S = 12.0
_NOTICE_KEYS = ("Note", "Information", "Error Message")


class AlphaVantageProvider:
    name = "alpha_vantage"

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
            URL,
            {
                "function": "GLOBAL_QUOTE",
                "symbol": symbol,
                "apikey": self._key,
            },
            label="Alpha Vantage",
        )
        return _parse(body, symbol)


def _parse(body: Any, symbol: str) -> Quote | None:
    if not isinstance(body, dict):
        raise ProviderError("Alpha Vantage response is not a JSON object")
    if any(key in body for key in _NOTICE_KEYS):
        raise ProviderError("Alpha Vantage returned a notice instead of a quote")
    row = body.get("Global Quote")
    if not isinstance(row, dict):
        return None
    price = number(row.get("05. price"))
    if price is None:
        return None
    return Quote(
        provider=AlphaVantageProvider.name,
        symbol=symbol,
        price=price,
        as_of=day(row.get("07. latest trading day")),
        url=DOCS_URL,
    )
