"""WHO Global Health Observatory (GHO) indicators and latest values. Keyless.

Terms (who.int/data/gho/info/gho-odata-api and the WHO data terms at
who.int/about/policies/publishing/data-policy/terms-and-conditions, checked 2026-12-31
from search excerpts; the GHO API page itself was not fetched in full): WHO data
compilations are licensed royalty-free for use, reproduction and distribution, subject
to the attribution given in the data's metadata. WHO's name and emblem may not be used
without prior written approval. WHO may amend its terms.

Risk: WHO says older GHO interfaces (Minerva front-end, Athena API) are retired,
and that the OData API has a planned deprecation. The base URL is one constant,
so a move needs one edit. Live check on 2026-12-31: the OData endpoint still answered.

Only indicators are searched by words in their names. Latest values are fetched only
when the query also names one of the countries below. Otherwise a record names the
indicator and its code, and the value must be read on the GHO site.
"""

import re
from datetime import date
from typing import Any

import httpx

from substantiate.domain.enums import SourceType
from substantiate.retrieval.interfaces import SearchResult
from substantiate.retrieval.providers.base import IntervalLimiter, ProviderError
from substantiate.retrieval.providers.market import get_json
from substantiate.retrieval.providers.statistics import COUNTRIES, countries_in

BASE = "https://ghoapi.azureedge.net/api"
PAGE = "https://www.who.int/data/gho"
INTERVAL_S = 0.5
MAX_INDICATORS = 2
MAX_VALUES = 3
_WORD = re.compile(r"[A-Za-z]{4,}")
_STOP = frozenset(
    {
        "what",
        "which",
        "when",
        "where",
        "about",
        "with",
        "from",
        "that",
        "this",
        "have",
        "were",
        "been",
        "they",
        "their",
        "there",
        "much",
        "many",
        "more",
        "most",
        "rate",
        "rates",
        "level",
        "levels",
        "data",
        "trend",
        "trends",
        "health",
    }
)
# GHO uses ISO 3166 alpha-3 codes; statistics.countries_in returns alpha-2.
ISO3 = {
    "DE": "DEU",
    "FR": "FRA",
    "IT": "ITA",
    "ES": "ESP",
    "GB": "GBR",
    "US": "USA",
    "CN": "CHN",
    "JP": "JPN",
    "IN": "IND",
    "BR": "BRA",
}


def indicator_terms(query: str) -> list[str]:
    """Words of 4+ letters for the indicator-name search, at most MAX_INDICATORS."""
    text = query.lower()
    for country in COUNTRIES:  # a country is a filter, not an indicator term
        text = text.replace(country, " ")
    terms: list[str] = []
    for word in _WORD.findall(text):
        lowered = word.lower()
        if lowered not in _STOP and lowered not in terms:
            terms.append(lowered)
    return terms[:MAX_INDICATORS]


class WhoGhoProvider:
    name = "who_gho"

    def __init__(
        self, client: httpx.Client, *, limiter: IntervalLimiter | None = None
    ) -> None:
        self._client = client
        self._limiter = limiter or IntervalLimiter(INTERVAL_S)

    def search(self, query: str) -> list[SearchResult]:
        if not query.strip():
            raise ValueError("query must not be blank")
        iso3 = next((ISO3[c] for c in countries_in(query) if c in ISO3), None)
        results: list[SearchResult] = []
        seen: set[str] = set()
        for term in indicator_terms(query):
            for code, label in self._indicators(term):
                if code in seen:
                    continue
                seen.add(code)
                values = self._values(code, iso3) if iso3 else []
                results.append(_indicator_result(code, label, iso3, values))
        return results

    def _indicators(self, term: str) -> list[tuple[str, str]]:
        body = get_json(
            self._client,
            self._limiter,
            f"{BASE}/Indicator",
            {"$filter": f"contains(IndicatorName,'{term}')", "$top": MAX_INDICATORS},
            label="WHO GHO",
        )
        rows = _rows(body)
        found: list[tuple[str, str]] = []
        for row in rows:
            code, label = row.get("IndicatorCode"), row.get("IndicatorName")
            if not isinstance(code, str) or not isinstance(label, str):
                continue
            if label.startswith("Archived"):
                continue
            found.append((code, label))
        return found

    def _values(self, code: str, iso3: str) -> list[dict[str, Any]]:
        # The code comes from the GHO catalogue above, and iso3 from ISO3; neither is
        # free text from the user, so the OData filter cannot be injected.
        body = get_json(
            self._client,
            self._limiter,
            f"{BASE}/{code}",
            {
                # GHO also publishes projected years; keep only years up to today.
                "$filter": f"SpatialDim eq '{iso3}' and TimeDim le {date.today().year}",
                "$orderby": "TimeDim desc",
                "$top": MAX_VALUES,
            },
            label="WHO GHO",
        )
        return _rows(body)


def _rows(body: Any) -> list[dict[str, Any]]:
    if not isinstance(body, dict):
        raise ProviderError("WHO GHO response is not a JSON object")
    rows = body.get("value")
    if not isinstance(rows, list):
        raise ProviderError("WHO GHO response has no value list")
    return [row for row in rows if isinstance(row, dict)]


def _indicator_result(
    code: str, label: str, iso3: str | None, values: list[dict[str, Any]]
) -> SearchResult:
    if iso3 and values:
        shown = "; ".join(_value_text(row) for row in values)
        text = (
            f"WHO GHO indicator {label} ({code}) for {iso3}, latest values: {shown}. "
            "Source: WHO Global Health Observatory."
        )
    else:
        text = (
            f"WHO GHO indicator {label} (code {code}). Values by country are on "
            "the GHO "
            "site; none were fetched for this query. "
            "Source: WHO Global Health Observatory."
        )
    return SearchResult(
        provider=WhoGhoProvider.name,
        title=f"WHO GHO: {label}",
        url=PAGE,
        origin=f"who_gho:{code}:{iso3 or 'none'}",
        source_type=SourceType.OFFICIAL_DOCUMENTATION,
        published_on=None,
        snippet=text[:500],
        record_text=text,
    )


def _value_text(row: dict[str, Any]) -> str:
    year = row.get("TimeDim")
    value = row.get("Value")
    dim = row.get("Dim1")
    qualifier = f" [{dim}]" if isinstance(dim, str) and dim else ""
    return f"{year}: {value}{qualifier}"
