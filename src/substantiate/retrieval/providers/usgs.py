"""USGS earthquake catalogue: significant recent earthquakes for quake queries. Keyless.

Terms (usgs.gov copyrights and credits, checked 2026-12-31 from the pasted USGS page):
USGS-authored data is in the US public domain. Credit is requested: cite the USGS. Some
multimedia may carry publicity rights and needs permission for commercial use; this
connector uses event data only.

The connector runs only when the query names earthquakes (or a close word). It asks for
the largest events of the last year (magnitude 4.5 and up) and cites each event with
its magnitude, place, UTC time, and USGS event page. It does not search other hazards.
"""

import re
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from typing import Any

import httpx

from substantiate.domain.enums import SourceType
from substantiate.retrieval.interfaces import SearchResult
from substantiate.retrieval.providers.base import IntervalLimiter, ProviderError
from substantiate.retrieval.providers.market import get_json

BASE = "https://earthquake.usgs.gov/fdsnws/event/1/query"
INTERVAL_S = 1.0
MAX_EVENTS = 3
MIN_MAGNITUDE = 4.5
LOOKBACK_DAYS = 365
_TRIGGER = re.compile(r"\b(earthquakes?|quakes?|seismic|tremors?)\b", re.IGNORECASE)


class UsgsQuakeProvider:
    name = "usgs_quakes"

    def __init__(
        self,
        client: httpx.Client,
        *,
        limiter: IntervalLimiter | None = None,
        today: Callable[[], date] = date.today,
    ) -> None:
        self._client = client
        self._limiter = limiter or IntervalLimiter(INTERVAL_S)
        self._today = today

    def search(self, query: str) -> list[SearchResult]:
        if not query.strip():
            raise ValueError("query must not be blank")
        if not _TRIGGER.search(query):
            return []
        start = self._today() - timedelta(days=LOOKBACK_DAYS)
        body = get_json(
            self._client,
            self._limiter,
            BASE,
            {
                "format": "geojson",
                "starttime": start.isoformat(),
                "minmagnitude": MIN_MAGNITUDE,
                "orderby": "magnitude",
                "limit": MAX_EVENTS,
            },
            label="USGS",
        )
        return [r for r in (_event_result(f) for f in _features(body)) if r is not None]


def _features(body: Any) -> list[dict[str, Any]]:
    if not isinstance(body, dict):
        raise ProviderError("USGS response is not a JSON object")
    features = body.get("features")
    if not isinstance(features, list):
        raise ProviderError("USGS response has no features list")
    return [f for f in features if isinstance(f, dict)]


def _event_result(feature: dict[str, Any]) -> SearchResult | None:
    props = feature.get("properties")
    if not isinstance(props, dict):
        return None
    title = props.get("title")
    url = props.get("url")
    mag = props.get("mag")
    place = props.get("place")
    when = props.get("time")
    if not all(isinstance(v, str) for v in (title, url, place)):
        return None
    if not isinstance(when, int | float):
        return None
    magnitude = (
        f"{float(mag):.1f}"
        if isinstance(mag, int | float) and not isinstance(mag, bool)
        else "unknown"
    )
    occurred = datetime.fromtimestamp(when / 1000, tz=UTC)
    text = (
        f"USGS earthquake: {title}. Magnitude {magnitude} at {place}, "
        f"{occurred.strftime('%Y-%m-%d %H:%M')} UTC. Source: USGS Earthquake Hazards "
        f"Program, {url}. US Government work (public domain); credit the USGS."
    )
    return SearchResult(
        provider=UsgsQuakeProvider.name,
        title=title,
        url=url,
        origin=url,
        source_type=SourceType.OFFICIAL_REPORT,
        published_on=occurred.date(),
        snippet=text[:500],
        record_text=text,
    )
