"""Nominatim (OpenStreetMap) geocoding: a named place to coordinates.

Keyless, but a contact is required. Usage policy, read 2026-12-31
(operations.osmfoundation.org/policies/nominatim):

- at most 1 request per second, and results must be cached on our side;
- a valid User-Agent identifying the application is required. Library defaults
  are refused, and the example.invalid placeholder got HTTP 403 in a live check;
- attribution: "© OpenStreetMap contributors", data under ODbL (licence to be
  verified).

The contact text comes from settings (NOMINATIM_CONTACT) and is never hard-coded.
With no contact, the provider is not registered.

Search runs only when the query asks for a location. The place name is extracted
from the question; a question with no extractable place makes no request.
"""

import re
from typing import Any

import httpx

from substantiate.domain.enums import SourceType
from substantiate.retrieval.interfaces import SearchResult
from substantiate.retrieval.providers.base import IntervalLimiter, ProviderError
from substantiate.retrieval.providers.market import get_json

API = "https://nominatim.openstreetmap.org/search"
INTERVAL_S = 1.0
CACHE_LIMIT = 500
_PLACE = re.compile(
    r"^\s*(?:where (?:is|are)|location of|coordinates (?:of|for)|address of|"
    r"latitude and longitude of|geocode)\s+(.+?)\s*\??\s*$",
    re.IGNORECASE,
)


class NominatimProvider:
    name = "nominatim"

    def __init__(
        self,
        client: httpx.Client,
        *,
        contact: str,
        limiter: IntervalLimiter | None = None,
    ) -> None:
        if not contact.strip():
            raise ValueError("Nominatim needs a contact identifier in its User-Agent")
        self._client = client
        self._headers = {"User-Agent": f"Substantiate/1.0 ({contact.strip()})"}
        self._limiter = limiter or IntervalLimiter(INTERVAL_S)
        self._cache: dict[str, list[SearchResult]] = {}

    def search(self, query: str) -> list[SearchResult]:
        match = _PLACE.match(query)
        if match is None:
            return []
        place = match.group(1)
        key = place.casefold()
        if key not in self._cache:
            body = get_json(
                self._client,
                self._limiter,
                API,
                {"q": place, "format": "jsonv2", "limit": 1},
                label="Nominatim",
                headers=self._headers,
            )
            if not isinstance(body, list):
                raise ProviderError("Nominatim response is not a list")
            if len(self._cache) >= CACHE_LIMIT:
                self._cache.clear()
            self._cache[key] = [_place(p) for p in body if _usable(p)]
        return list(self._cache[key])


def _usable(item: Any) -> bool:
    return (
        isinstance(item, dict)
        and isinstance(item.get("display_name"), str)
        and "lat" in item
        and "lon" in item
        and "osm_type" in item
        and "osm_id" in item
    )


def _place(item: dict[str, Any]) -> SearchResult:
    name = str(item["display_name"])
    osm_type = str(item["osm_type"])
    osm_id = str(item["osm_id"])
    url = f"https://www.openstreetmap.org/{osm_type}/{osm_id}"
    text = (
        f"Place: {name}. Coordinates: latitude {item['lat']}, "
        f"longitude {item['lon']}. OpenStreetMap feature {item.get('class', '?')}/"
        f"{item.get('type', '?')}. Source: {url}. "
        "Data © OpenStreetMap contributors, ODbL (licence to be verified)."
    )
    return SearchResult(
        provider=NominatimProvider.name,
        title=f"Geocoded: {name}",
        url=url,
        origin=f"osm:{osm_type}:{osm_id}",
        source_type=SourceType.OTHER,
        published_on=None,
        snippet=text[:500],
        record_text=text,
    )
