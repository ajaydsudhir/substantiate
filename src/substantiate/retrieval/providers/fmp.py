"""Financial Modeling Prep (FMP): latest quote of a ticker (stable API).

Needs an API key, sent as the `apikey` parameter. Without a key the provider is
disabled: it makes no request and returns nothing.

The free plan allows 250 requests a day. A per-day cap is not enforced here; a run
can use up the day's quota. Terms (site.financialmodelingprep.com/terms-of-service):
personal, non-business, non-commercial use only. Public display, distribution and
derivative works need prior written approval from FMP, so this connector is for
private use.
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

URL = "https://financialmodelingprep.com/stable/quote"
PAGE_URL = "https://site.financialmodelingprep.com/developer/docs/stable/quote"
INTERVAL_S = 0.5


class FmpProvider:
    name = "fmp"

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
            {"symbol": symbol, "apikey": self._key},
            label="FMP",
        )
        return _parse(body, symbol)


def _parse(body: Any, symbol: str) -> Quote | None:
    if not isinstance(body, list):
        raise ProviderError("FMP response is not a list")
    if not body or not isinstance(body[0], dict):
        return None
    row = body[0]
    price = number(row.get("price"))
    stamp = number(row.get("timestamp"))
    if price is None:
        return None
    as_of = datetime.fromtimestamp(stamp, UTC).date() if stamp is not None else None
    return Quote(
        provider=FmpProvider.name,
        symbol=symbol,
        price=price,
        as_of=as_of,
        url=PAGE_URL,
    )
