"""US Census Bureau: curated national ACS 5-year estimates. Needs CENSUS_API_KEY.

Terms (census.gov Data API terms of service, read from the pasted page 2026-12-31): use
is under the Census Data API usage agreement. Products that use the API must state:
"This product uses the Census Bureau Data API but is not endorsed or certified by the
Census Bureau." Records carry that sentence. Individual people must not be identified.
The API now requires a key; the key is sent as a query parameter, so provider errors
name the status only and never the URL.

Variables are curated, as in the other statistics connectors: a query must name a topic
from TOPICS and a US word. The API has no text search. The data year is two years
before the current year, because ACS 5-year estimates lag about one year after release.
This is an assumption, not a verified release calendar.
"""

from datetime import date
from typing import Any

import httpx

from substantiate.domain.enums import SourceType
from substantiate.retrieval.interfaces import SearchResult
from substantiate.retrieval.providers.base import IntervalLimiter, ProviderError
from substantiate.retrieval.providers.market import get_json

API = "https://api.census.gov/data/{year}/acs/acs5"
INTERVAL_S = 0.2  # Census publishes no per-second limit; this is a conservative cap.
ATTRIBUTION = (
    "This product uses the Census Bureau Data API but is not endorsed or certified "
    "by the Census Bureau."
)
# topic words -> (ACS variable, label)
TOPICS: dict[str, tuple[str, str]] = {
    "population": ("B01003_001E", "total population"),
    "income": ("B19013_001E", "median household income (dollars)"),
    "unemployed": ("B23025_005E", "unemployed civilians, 16 and over"),
}
_US = ("us", "united states", "american", "america", "census", "u.s.")


def topics_in(query: str) -> list[tuple[str, str]]:
    lowered = query.lower()
    if not any(word in lowered for word in _US):
        return []
    return [spec for word, spec in TOPICS.items() if word in lowered]


class CensusProvider:
    name = "census"

    def __init__(
        self,
        client: httpx.Client,
        *,
        api_key: str,
        today: date | None = None,
        limiter: IntervalLimiter | None = None,
    ) -> None:
        if not api_key.strip():
            raise ValueError("Census needs an API key")
        self._client = client
        self._key = api_key
        self._today = today or date.today()
        self._limiter = limiter or IntervalLimiter(INTERVAL_S)

    def search(self, query: str) -> list[SearchResult]:
        topics = topics_in(query)
        if not topics:
            return []
        year = self._today.year - 2
        results: list[SearchResult] = []
        for variable, label in topics:
            body = get_json(
                self._client,
                self._limiter,
                API.format(year=year),
                {
                    "get": f"NAME,{variable}",
                    "for": "us:1",
                    "key": self._key,
                },
                label="Census",
            )
            value = _value(body, variable)
            if value is not None:
                results.append(_result(year, variable, label, value))
        return results


def _value(body: Any, variable: str) -> float | None:
    if not isinstance(body, list) or len(body) < 2 or not isinstance(body[0], list):
        raise ProviderError("Census response is not a header and rows table")
    header = body[0]
    if variable not in header:
        raise ProviderError("Census response lacks the requested variable")
    raw = body[1][header.index(variable)]
    try:
        value = float(raw)
    except TypeError, ValueError:
        return None
    # Census uses large negative sentinel codes for unavailable estimates.
    return None if value < 0 else value


def _result(year: int, variable: str, label: str, value: float) -> SearchResult:
    url = "https://www.census.gov/data/developers/data-sets/acs-5year.html"
    text = (
        f"ACS 5-year {year} estimate, United States: {label} ({variable}) = "
        f"{value:,.0f}. Source: US Census Bureau American Community Survey, {url}. "
        f"{ATTRIBUTION}"
    )
    return SearchResult(
        provider=CensusProvider.name,
        title=f"Census ACS {year}: {label}",
        url=url,
        origin=f"census:{variable}:{year}",
        source_type=SourceType.OFFICIAL_REPORT,
        published_on=None,
        snippet=text[:500],
        record_text=text,
    )
