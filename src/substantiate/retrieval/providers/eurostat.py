"""Eurostat (dissemination API, JSON-stat 2.0): EU inflation by country. Keyless.

Terms (ec.europa.eu/eurostat/help/copyright-notice, checked 2026-12-31): reuse is free
with the source credited, a disclaimer that Eurostat is not responsible for the reuse,
and a statement of any modification (Commission Decision 2011/833/EU). This project
states all three in its records.
"""

from typing import Any

from substantiate.retrieval.providers.base import ProviderError
from substantiate.retrieval.providers.market import get_json, number
from substantiate.retrieval.providers.statistics import (
    LATEST_PERIODS,
    CuratedProvider,
    Point,
    Series,
    newest_first,
)

URL = "https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data/{code}"
PAGE = "https://ec.europa.eu/eurostat/web/hicp/information-data"
INTERVAL_S = 0.5
# Eurostat covers EU members; a country outside this set is not requested.
EU_MEMBERS = frozenset({"DE", "FR", "IT", "ES"})
# Fixed filters: all-items HICP, annual rate of change.
FILTERS = {"coicop": "CP00", "unit": "RCH_A"}

CATALOGUE: tuple[Series, ...] = (
    Series(
        provider="eurostat",
        code="prc_hicp_manr",
        title="Harmonised consumer price inflation (HICP, all items)",
        topics=frozenset({"inflation", "hicp", "prices"}),
        unit="percent, annual rate of change",
        frequency="monthly",
        needs_country=True,
        source="Eurostat, dataset prc_hicp_manr",
        url=PAGE,
    ),
)


class EurostatProvider(CuratedProvider):
    name = "eurostat"
    catalogue = CATALOGUE
    interval_s = INTERVAL_S

    def _fetch(self, series: Series, country: str | None) -> list[Point]:
        if country not in EU_MEMBERS:
            return []
        body = get_json(
            self._client,
            self._limiter,
            URL.format(code=series.code),
            {
                "format": "JSON",
                "lang": "EN",
                "geo": country,
                "lastTimePeriod": LATEST_PERIODS,
                **FILTERS,
            },
            label="Eurostat",
        )
        return _points(body)


def _points(body: Any) -> list[Point]:
    """JSON-stat. If every dimension but time has size 1, position = time position."""
    if not isinstance(body, dict) or "dimension" not in body or "value" not in body:
        raise ProviderError("Eurostat response is not JSON-stat")
    ids, sizes = body.get("id"), body.get("size")
    if not (isinstance(ids, list) and isinstance(sizes, list) and "time" in ids):
        raise ProviderError("Eurostat response has no time dimension")
    if any(size != 1 for dim, size in zip(ids, sizes, strict=True) if dim != "time"):
        raise ProviderError("Eurostat response has more than one series")
    index = body["dimension"]["time"]["category"]["index"]
    period_of = {position: period for period, position in index.items()}
    values = body["value"]
    cells = values.items() if isinstance(values, dict) else enumerate(values or [])
    points: list[Point] = []
    for position, value in cells:
        period = period_of.get(int(position))
        measured = number(value)
        if period is not None and measured is not None:
            points.append(Point(period, measured))
    return newest_first(points)
