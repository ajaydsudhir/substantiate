"""Shared helpers for the market-data connectors (task 8.3).

A market query names tickers in capitals, such as "AAPL". A word counts as a ticker
only when the user wrote it in capitals, so ordinary lowercase words never trigger a
lookup. A few capitalised acronyms are excluded.

Every connector sends its key in the URL or parameters. An httpx error message holds
the URL, so errors are re-raised as ProviderError without the URL or the original
exception chained. The same rule as FRED (fred.py).
"""

import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from typing import Any

import httpx

from substantiate.domain.enums import SourceType
from substantiate.retrieval.interfaces import SearchResult
from substantiate.retrieval.providers.base import IntervalLimiter, ProviderError

MAX_TICKERS = 3
_TICKER = re.compile(r"\b[A-Z]{1,5}\b")
_NOT_TICKERS = frozenset(
    {"A", "I", "US", "USA", "AI", "CEO", "CFO", "EPS", "ETF", "IPO"}
)


@dataclass(frozen=True)
class Quote:
    provider: str
    symbol: str
    price: float
    as_of: date | None
    url: str


def tickers_in(query: str) -> list[str]:
    """Tickers the user wrote in capitals, first occurrence first, at most three."""
    found: list[str] = []
    for word in _TICKER.findall(query):
        if word not in _NOT_TICKERS and word not in found:
            found.append(word)
    return found[:MAX_TICKERS]


def search_quotes(
    query: str,
    fetch: Callable[[str], Quote | None],
    *,
    enabled: bool,
    limit: int,
) -> list[SearchResult]:
    """One result per ticker that has a price. A disabled provider makes no request."""
    if not query.strip():
        raise ValueError("query must not be blank")
    if not enabled:
        return []
    results: list[SearchResult] = []
    for symbol in tickers_in(query)[:limit]:
        quote = fetch(symbol)
        if quote is not None:
            results.append(quote_result(quote))
    return results


def quote_result(quote: Quote) -> SearchResult:
    when = quote.as_of.isoformat() if quote.as_of else "date unknown"
    return SearchResult(
        provider=quote.provider,
        title=f"{quote.symbol} price {quote.price:g} ({when})",
        url=quote.url,
        origin=f"{quote.provider}:{quote.symbol}",
        source_type=SourceType.OTHER,
        published_on=quote.as_of,
        snippet=(
            f"{quote.symbol} price {quote.price:g} as of {when}, from {quote.provider}."
        ),
    )


def get_json(
    client: httpx.Client,
    limiter: IntervalLimiter,
    url: str,
    params: dict[str, Any],
    *,
    label: str,
    headers: dict[str, str] | None = None,
) -> Any:
    limiter.wait()
    try:
        response = client.get(url, params=params, headers=headers)
    except httpx.HTTPError as error:
        # Name the failure only: the message would carry the key-bearing URL.
        raise ProviderError(f"{label} request failed: {type(error).__name__}") from None
    if response.status_code >= 400:
        raise ProviderError(f"{label} returned HTTP {response.status_code}")
    try:
        return response.json()
    except ValueError:
        raise ProviderError(f"{label} response is not JSON") from None


def number(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        return float(value)
    except TypeError, ValueError:
        return None


def day(text: Any) -> date | None:
    try:
        return date.fromisoformat(text[:10]) if isinstance(text, str) else None
    except ValueError:
        return None


def normalise_key(key: str | None) -> str | None:
    return key.strip() if key and key.strip() else None
