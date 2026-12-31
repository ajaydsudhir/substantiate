"""World Bank (API v2): annual indicators for a country. Keyless.

Terms (worldbank.org/en/about/legal/terms-of-use-for-datasets, checked 2026-12-31):
non-commercial use, attribution to the World Bank Group, no derivative or commercial
use of the Materials, and "reasonable request volume". This project uses it for private
research only.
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

URL = "https://api.worldbank.org/v2/country/{country}/indicator/{code}"
INTERVAL_S = 0.5
_SOURCE = "World Bank, indicator {code}"
_PAGE = "https://data.worldbank.org/indicator/{code}"


def _series(code: str, title: str, topics: set[str], unit: str) -> Series:
    return Series(
        provider="world_bank",
        code=code,
        title=title,
        topics=frozenset(topics),
        unit=unit,
        frequency="annual",
        needs_country=True,
        source=_SOURCE.format(code=code),
        url=_PAGE.format(code=code),
    )


CATALOGUE: tuple[Series, ...] = (
    _series(
        "NY.GDP.MKTP.KD.ZG",
        "GDP growth (annual %)",
        {"gdp", "growth", "economy", "economic"},
        "percent per year",
    ),
    _series(
        "FP.CPI.TOTL.ZG",
        "Inflation, consumer prices (annual %)",
        {"inflation", "prices", "cpi"},
        "percent per year",
    ),
    _series(
        "SL.UEM.TOTL.ZS",
        "Unemployment, total (% of labour force)",
        {"unemployment", "unemployed", "jobless"},
        "percent of labour force",
    ),
    _series(
        "SP.POP.TOTL",
        "Population, total",
        {"population", "people", "inhabitants"},
        "people",
    ),
)


class WorldBankProvider(CuratedProvider):
    name = "world_bank"
    catalogue = CATALOGUE
    interval_s = INTERVAL_S

    def _fetch(self, series: Series, country: str | None) -> list[Point]:
        body = get_json(
            self._client,
            self._limiter,
            URL.format(country=country, code=series.code),
            {"format": "json", "mrv": LATEST_PERIODS},
            label="World Bank",
        )
        return _points(body)


def _points(body: Any) -> list[Point]:
    if not isinstance(body, list) or not body or not isinstance(body[0], dict):
        raise ProviderError("World Bank response is not a list")
    if "message" in body[0]:
        raise ProviderError("World Bank returned an error message")
    rows = body[1] if len(body) > 1 else None
    if rows is None:
        return []
    if not isinstance(rows, list):
        raise ProviderError("World Bank response has no data list")
    points: list[Point] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        value = number(row.get("value"))
        period = row.get("date")
        if value is None or not isinstance(period, str):
            continue
        points.append(Point(period, value))
    return newest_first(points)
