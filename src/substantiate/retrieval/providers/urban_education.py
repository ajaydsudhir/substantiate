"""Urban Institute Education Data Portal: IPEDS college directory for a named US state.

Terms (educationdata.urban.org/documentation, read 2026-12-31): all data are licensed
under the Open Data Commons Attribution License (ODC-By) v1.0. Users must cite both the
portal and the dataset. The page states no key and no rate limit. Commercial use is not
addressed. This connector calls at 1 request per second as this project's own cap.

The API has no text search. Filters work as `?variable=value` (documented; verified with
fips=6 for California). One request with per_page=1000 returned all 668 California rows
for 2024, with next null, so the whole state is matched client-side. The query must name
a state from STATE_FIPS and a school word. The year is two years back: an assumption.
"""

import re
from datetime import date
from typing import Any

import httpx

from substantiate.domain.enums import SourceType
from substantiate.retrieval.interfaces import SearchResult
from substantiate.retrieval.providers.base import IntervalLimiter, ProviderError
from substantiate.retrieval.providers.market import get_json

API = (
    "https://educationdata.urban.org/api/v1/college-university/ipeds/directory/{year}/"
)
INTERVAL_S = 1.0
PAGE_SIZE = 1000  # one state (up to ~700 institutions) fits in one page
MAX_RESULTS = 3
YEAR_LAG = 2  # IPEDS directory data lag; an assumption, not a verified release date.
STATE_FIPS: dict[str, int] = {
    "california": 6,
    "texas": 48,
    "florida": 12,
    "new york": 36,
    "illinois": 17,
    "massachusetts": 25,
    "washington": 53,
    "ohio": 39,
    "georgia": 13,
    "pennsylvania": 42,
}
_SCHOOL = re.compile(r"\b(college|colleges|university|universities|school|schools)\b")
_STOP = {"college", "university", "school", "state", "about", "list", "the", "and"}


def state_in(query: str) -> int | None:
    lowered = query.lower()
    for name, fips in STATE_FIPS.items():
        if name in lowered:
            return fips
    return None


class UrbanEducationProvider:
    name = "urban_education"

    def __init__(
        self,
        client: httpx.Client,
        *,
        today: date | None = None,
        limiter: IntervalLimiter | None = None,
    ) -> None:
        self._client = client
        self._year = (today or date.today()).year - YEAR_LAG
        self._limiter = limiter or IntervalLimiter(INTERVAL_S)

    def search(self, query: str) -> list[SearchResult]:
        fips = state_in(query)
        if fips is None or not _SCHOOL.search(query.lower()):
            return []
        words = _name_words(query)
        if not words:
            return []
        body = get_json(
            self._client,
            self._limiter,
            API.format(year=self._year),
            {"fips": fips, "per_page": PAGE_SIZE},
            label="Urban Education Data Portal",
        )
        institutions = _institutions(body)
        matched = [
            row
            for row in institutions
            if any(word in row["name"].lower() for word in words)
        ]
        return [_result(row, self._year) for row in matched[:MAX_RESULTS]]


def _name_words(query: str) -> list[str]:
    words = re.findall(r"[a-z]{4,}", query.lower())
    return [
        w
        for w in dict.fromkeys(words)
        if w not in _STOP
        and w not in STATE_FIPS
        and not any(w in state for state in STATE_FIPS)
    ]


def _institutions(body: Any) -> list[dict[str, Any]]:
    if not isinstance(body, dict) or not isinstance(body.get("results"), list):
        raise ProviderError("Urban Education Data Portal response has no results list")
    rows: list[dict[str, Any]] = []
    for item in body["results"]:
        if not isinstance(item, dict) or not isinstance(item.get("inst_name"), str):
            continue
        rows.append(
            {
                "name": item["inst_name"],
                "city": item.get("city") if isinstance(item.get("city"), str) else "",
                "state": item.get("state_abbr")
                if isinstance(item.get("state_abbr"), str)
                else "",
                "unitid": item.get("unitid"),
            }
        )
    return rows


def _result(row: dict[str, Any], year: int) -> SearchResult:
    place = (
        ", ".join(p for p in (row["city"], row["state"]) if p) or "location not given"
    )
    text = (
        f"IPEDS directory {year}: {row['name']} ({place}), unit ID {row['unitid']}. "
        "Source: Urban Institute Education Data Portal, "
        "https://educationdata.urban.org/documentation/, from NCES IPEDS. "
        "Licence: ODC-By 1.0; cite the portal and the dataset."
    )
    return SearchResult(
        provider=UrbanEducationProvider.name,
        title=f"{row['name']} (IPEDS {year})",
        url="https://educationdata.urban.org/documentation/",
        origin=f"urban_ipeds:{row['unitid']}:{year}",
        source_type=SourceType.OFFICIAL_REPORT,
        published_on=None,
        snippet=text[:500],
        record_text=text,
    )
