"""NOAA NCEI Climate Data Online: curated daily US observations. Needs NOAA_CDO_TOKEN.

Terms and limits (NCEI Climate Data Online web services page, read 2026-12-31): an
access token is required, sent as the header `token`. Each token is limited to 5
requests per second and 10,000 requests per day. The API has no text search, so this
connector uses a curated scope: dataset GHCND (daily summaries), US-wide location
FIPS:US, and the datatypes TMAX, TMIN and PRCP. The daily limit is not tracked in code;
at 3 requests per question the per-process pace stays under it, but a shared token needs
a central count.

Licence: NOAA's open-data policy page returned HTTP 403 when checked, and the web
services page states no licence. Records cite NCEI as the source. The licence is
UNVERIFIED and must be confirmed by the owner before any public use.

Units: requests use units=metric. The unit of each value is not confirmed against a live
response; the record states the datatype, not a unit, until that check runs.
"""

from datetime import date, timedelta
from typing import Any

import httpx

from substantiate.domain.enums import SourceType
from substantiate.retrieval.interfaces import SearchResult
from substantiate.retrieval.providers.base import IntervalLimiter, ProviderError
from substantiate.retrieval.providers.market import get_json

API = "https://www.ncei.noaa.gov/cdo-web/api/v2/data"
INTERVAL_S = 0.2  # 5 requests per second per token
WINDOW_DAYS = 14
MAX_RESULTS = 3
# topic words -> (datatype, label)
TOPICS: dict[str, tuple[str, str]] = {
    "temperature": ("TMAX", "daily maximum temperature"),
    "hot": ("TMAX", "daily maximum temperature"),
    "cold": ("TMIN", "daily minimum temperature"),
    "rain": ("PRCP", "daily precipitation"),
    "precipitation": ("PRCP", "daily precipitation"),
}
_US = ("us", "united states", "usa", "u.s.", "america", "american", "nationwide")


def topics_in(query: str) -> list[tuple[str, str]]:
    lowered = query.lower()
    if not any(word in lowered for word in _US):
        return []
    found: list[tuple[str, str]] = []
    for word, spec in TOPICS.items():
        if word in lowered and spec not in found:
            found.append(spec)
    return found


class NoaaCdoProvider:
    name = "noaa_cdo"

    def __init__(
        self,
        client: httpx.Client,
        *,
        token: str,
        today: date | None = None,
        limiter: IntervalLimiter | None = None,
    ) -> None:
        if not token.strip():
            raise ValueError("NOAA CDO needs a token")
        self._client = client
        self._token = token
        self._today = today or date.today()
        self._limiter = limiter or IntervalLimiter(INTERVAL_S)

    def search(self, query: str) -> list[SearchResult]:
        topics = topics_in(query)
        if not topics:
            return []
        end = self._today
        start = end - timedelta(days=WINDOW_DAYS)
        results: list[SearchResult] = []
        for datatype, label in topics:
            body = get_json(
                self._client,
                self._limiter,
                API,
                {
                    "datasetid": "GHCND",
                    "datatypeid": datatype,
                    "locationid": "FIPS:US",
                    "startdate": start.isoformat(),
                    "enddate": end.isoformat(),
                    "sortfield": "date",
                    "sortorder": "desc",
                    "limit": MAX_RESULTS,
                    "units": "metric",
                },
                label="NOAA CDO",
                headers={"token": self._token},
            )
            results.extend(_observations(body, datatype, label))
        return results


def _observations(body: Any, datatype: str, label: str) -> list[SearchResult]:
    if not isinstance(body, dict):
        raise ProviderError("NOAA CDO response is not a JSON object")
    # An empty window has no results key: that is no data, not an error.
    rows = body.get("results", [])
    if not isinstance(rows, list):
        raise ProviderError("NOAA CDO results is not a list")
    found: list[SearchResult] = []
    for row in rows:
        if not isinstance(row, dict) or not isinstance(row.get("value"), (int, float)):
            continue
        day = _day(row.get("date"))
        station = row.get("station") if isinstance(row.get("station"), str) else "?"
        text = (
            f"NOAA GHCND {label} ({datatype}) at station {station} on "
            f"{day.isoformat() if day else 'unknown date'}: {row['value']}. "
            "Source: NOAA National Centers for Environmental Information, Climate Data "
            "Online, https://www.ncei.noaa.gov/cdo-web/. Licence unverified; see the "
            "provider notes."
        )
        found.append(
            SearchResult(
                provider=NoaaCdoProvider.name,
                title=f"NOAA {datatype} {day.isoformat() if day else ''}".strip(),
                url="https://www.ncei.noaa.gov/cdo-web/",
                origin=f"noaa_cdo:{datatype}:{station}",
                source_type=SourceType.OFFICIAL_REPORT,
                published_on=day,
                snippet=text[:500],
                record_text=text,
            )
        )
    return found[:MAX_RESULTS]


def _day(value: Any) -> date | None:
    if not isinstance(value, str):
        return None
    try:
        return date.fromisoformat(value[:10])
    except ValueError:
        return None
