"""FRED (St. Louis Fed): series search and observations, with vintage windows.

Needs an API key, sent as the `api_key` query parameter. Without a key the provider is
disabled: it makes no request and returns nothing.

The key is in the URL, and an httpx error message contains the URL. So errors are
re-raised as ProviderError without the URL or the original exception chained.

Vintage: `realtime_start` and `realtime_end` select the data as it was published
in that window. FRED defaults both to today, so a historical view must pass them.
"""

from dataclasses import dataclass
from datetime import date
from typing import Any

import httpx

from substantiate.domain.enums import SourceType
from substantiate.retrieval.interfaces import SearchResult
from substantiate.retrieval.providers.base import IntervalLimiter, ProviderError

FRED_URL = "https://api.stlouisfed.org/fred"
SERIES_URL = "https://fred.stlouisfed.org/series/{series_id}"
INTERVAL_S = 0.5  # FRED allows 120 requests a minute; stay well under it


@dataclass(frozen=True)
class FredObservation:
    series_id: str
    date: date
    # None when FRED reports no value for the date (it sends a non-number then).
    value: float | None
    realtime_start: date
    realtime_end: date
    url: str


class FredProvider:
    name = "fred"

    def __init__(
        self,
        client: httpx.Client,
        *,
        api_key: str | None,
        max_results: int = 5,
        limiter: IntervalLimiter | None = None,
    ) -> None:
        if max_results < 1:
            raise ValueError("max_results must be at least 1")
        self._client = client
        self._key = api_key.strip() if api_key and api_key.strip() else None
        self._max_results = max_results
        self._limiter = limiter or IntervalLimiter(INTERVAL_S)

    @property
    def enabled(self) -> bool:
        return self._key is not None

    def search(self, query: str) -> list[SearchResult]:
        if not query.strip():
            raise ValueError("query must not be blank")
        if not self.enabled:
            return []
        body = self._get(
            "/series/search",
            search_text=query,
            limit=self._max_results,
        )
        results: list[SearchResult] = []
        for series in _list(body, "seriess"):
            series_id, title = series.get("id"), series.get("title")
            if not (isinstance(series_id, str) and isinstance(title, str)):
                continue
            results.append(
                SearchResult(
                    provider=self.name,
                    title=f"{title} ({series_id})",
                    url=SERIES_URL.format(series_id=series_id),
                    origin=f"fred:{series_id}",
                    source_type=SourceType.OFFICIAL_REPORT,
                    published_on=_day(series.get("last_updated")),
                    snippet=_snippet(series),
                )
            )
        return results

    def observations(
        self,
        series_id: str,
        *,
        realtime_start: date | None = None,
        realtime_end: date | None = None,
    ) -> list[FredObservation]:
        """Observations of one series, as published in the realtime window."""
        if not series_id.strip():
            raise ValueError("series_id must not be blank")
        if not self.enabled:
            return []
        params: dict[str, Any] = {"series_id": series_id.strip()}
        if realtime_start:
            params["realtime_start"] = realtime_start.isoformat()
        if realtime_end:
            params["realtime_end"] = realtime_end.isoformat()
        body = self._get("/series/observations", **params)
        url = SERIES_URL.format(series_id=series_id.strip())
        found: list[FredObservation] = []
        for row in _list(body, "observations"):
            when = _day(row.get("date"))
            start = _day(row.get("realtime_start"))
            end = _day(row.get("realtime_end"))
            if when is None or start is None or end is None:
                continue
            found.append(
                FredObservation(
                    series_id=series_id.strip(),
                    date=when,
                    value=_number(row.get("value")),
                    realtime_start=start,
                    realtime_end=end,
                    url=url,
                )
            )
        return found

    def _get(self, path: str, **params: Any) -> dict[str, Any]:
        self._limiter.wait()
        query = {"api_key": self._key, "file_type": "json", **params}
        try:
            response = self._client.get(FRED_URL + path, params=query)
        except httpx.HTTPError as error:
            # Name the failure only: the message would carry the key-bearing URL.
            raise ProviderError(
                f"FRED request failed: {type(error).__name__}"
            ) from None
        if response.status_code >= 400:
            raise ProviderError(f"FRED returned HTTP {response.status_code}")
        body = response.json()
        if not isinstance(body, dict):
            raise ProviderError("FRED response is not a JSON object")
        return body


def _list(body: dict[str, Any], key: str) -> list[dict[str, Any]]:
    rows = body.get(key)
    if not isinstance(rows, list):
        raise ProviderError(f"FRED response has no {key} list")
    return [row for row in rows if isinstance(row, dict)]


def _snippet(series: dict[str, Any]) -> str:
    parts = [
        str(series.get(key))
        for key in ("frequency", "units", "observation_end")
        if series.get(key)
    ]
    return ", ".join(parts) or "FRED series"


def _day(text: Any) -> date | None:
    try:
        return date.fromisoformat(text[:10]) if isinstance(text, str) else None
    except ValueError:
        return None


def _number(text: Any) -> float | None:
    try:
        return float(text)
    except TypeError, ValueError:
        return None
