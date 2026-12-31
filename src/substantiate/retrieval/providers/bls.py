"""US Bureau of Labor Statistics: curated national series, latest values. Optional key.

Terms and limits (bls.gov Public Data API FAQ, checked 2026-12-31 from the pasted FAQ):
Version 2 needs a free registration key and gives higher limits (50 requests per 10
seconds in the table shown on the page). Version 1 needs no key and has lower limits;
its daily limit is not verified here. Keys renew yearly. BLS data are US government
works. The FAQ does not state an attribution wording, so the record names BLS as source.

Series are curated, as in the statistics connectors: a query must name a topic from
TOPICS. The API needs series IDs, and it has no text search. Values are the latest three
months returned.
"""

from collections.abc import Callable
from datetime import date
from typing import Any

import httpx

from substantiate.domain.enums import SourceType
from substantiate.retrieval.interfaces import SearchResult
from substantiate.retrieval.providers.base import IntervalLimiter, ProviderError

V1 = "https://api.bls.gov/publicAPI/v1/timeseries/data/"
V2 = "https://api.bls.gov/publicAPI/v2/timeseries/data/"
INTERVAL_S = 1.0
LATEST = 3
# topic words -> (series id, label)
TOPICS: dict[str, tuple[str, str]] = {
    "inflation": (
        "CUUR0000SA0",
        "CPI-U, all items, US city average (not seasonally adjusted)",
    ),
    "cpi": (
        "CUUR0000SA0",
        "CPI-U, all items, US city average (not seasonally adjusted)",
    ),
    "unemployment": ("LNS14000000", "Unemployment rate, US, seasonally adjusted"),
}


def topics_in(query: str) -> list[tuple[str, str]]:
    """(series id, label) for each curated topic the query names, without repeats."""
    words = {w.strip(".,?!:;()").lower() for w in query.split()}
    found: list[tuple[str, str]] = []
    for word, series in TOPICS.items():
        if word in words and series not in found:
            found.append(series)
    return found


class BlsProvider:
    name = "bls"

    def __init__(
        self,
        client: httpx.Client,
        *,
        registration_key: str | None = None,
        limiter: IntervalLimiter | None = None,
        today: Callable[[], date] = date.today,
    ) -> None:
        key = (registration_key or "").strip() or None
        self._client = client
        self._key = key
        self._limiter = limiter or IntervalLimiter(INTERVAL_S)
        self._today = today

    def search(self, query: str) -> list[SearchResult]:
        if not query.strip():
            raise ValueError("query must not be blank")
        chosen = topics_in(query)
        if not chosen:
            return []
        body = self._fetch([sid for sid, _ in chosen])
        series = _series(body)
        results: list[SearchResult] = []
        for sid, label in chosen:
            if sid in series:
                results.append(_series_result(sid, label, series[sid]))
        return results

    def _fetch(self, ids: list[str]) -> Any:
        self._limiter.wait()
        year = self._today().year
        payload: dict[str, Any] = {
            "seriesid": ids,
            "startyear": str(year - 2),
            "endyear": str(year),
        }
        url = V1
        if self._key is not None:
            payload["registrationkey"] = self._key
            url = V2
        try:
            response = self._client.post(url, json=payload)
        except httpx.HTTPError as error:
            raise ProviderError(f"BLS request failed: {type(error).__name__}") from None
        if response.status_code >= 400:
            raise ProviderError(f"BLS returned HTTP {response.status_code}")
        try:
            return response.json()
        except ValueError:
            raise ProviderError("BLS response is not JSON") from None


def _series(body: Any) -> dict[str, list[dict[str, Any]]]:
    """Series id -> data rows, newest first. Raises on a failed BLS request."""
    if not isinstance(body, dict):
        raise ProviderError("BLS response is not a JSON object")
    if body.get("status") != "REQUEST_SUCCEEDED":
        raise ProviderError("BLS request did not succeed")
    results = body.get("Results")
    rows = results.get("series") if isinstance(results, dict) else None
    if not isinstance(rows, list):
        raise ProviderError("BLS response has no series list")
    found: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        if isinstance(row, dict) and isinstance(row.get("seriesID"), str):
            data = row.get("data")
            found[row["seriesID"]] = (
                [d for d in data if isinstance(d, dict)]
                if isinstance(data, list)
                else []
            )
    return found


def _series_result(sid: str, label: str, data: list[dict[str, Any]]) -> SearchResult:
    shown = (
        "; ".join(
            f"{d.get('periodName')} {d.get('year')}: {d.get('value')}"
            for d in data[:LATEST]
        )
        or "no values returned"
    )
    text = (
        f"BLS series {sid}, {label}: latest values {shown}. "
        "Source: US Bureau of Labor Statistics."
    )
    return SearchResult(
        provider=BlsProvider.name,
        title=f"BLS {sid}: {label}",
        url=f"https://data.bls.gov/timeseries/{sid}",
        origin=f"bls:{sid}",
        source_type=SourceType.OFFICIAL_REPORT,
        published_on=None,
        snippet=text[:500],
        record_text=text,
    )
