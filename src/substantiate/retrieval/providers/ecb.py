"""European Central Bank (data portal API): euro exchange rates. Keyless.

Terms (ecb.europa.eu/services/disclaimer, checked 2026-12-31): free use of the
information, provided it appears accurately and the ECB is cited as the source. Any
modification (for example a growth rate) must be stated explicitly. This project
states its calculations and uses the data for private research.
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

URL = "https://data-api.ecb.europa.eu/service/data/EXR/{key}"
PAGE = "https://data.ecb.europa.eu/data/datasets/EXR"
INTERVAL_S = 0.5


def _series(key: str, title: str, topics: set[str], unit: str) -> Series:
    return Series(
        provider="ecb",
        code=key,
        title=title,
        topics=frozenset(topics),
        unit=unit,
        frequency="monthly",
        needs_country=False,
        source=f"European Central Bank, EXR series {key}",
        url=PAGE,
    )


CATALOGUE: tuple[Series, ...] = (
    _series(
        "M.USD.EUR.SP00.A",
        "US dollar per euro, monthly average",
        {"dollar", "usd"},
        "USD per EUR",
    ),
    _series(
        "M.GBP.EUR.SP00.A",
        "Pound sterling per euro, monthly average",
        {"pound", "sterling", "gbp"},
        "GBP per EUR",
    ),
    _series(
        "M.JPY.EUR.SP00.A",
        "Japanese yen per euro, monthly average",
        {"yen", "jpy"},
        "JPY per EUR",
    ),
)


class EcbProvider(CuratedProvider):
    name = "ecb"
    catalogue = CATALOGUE
    interval_s = INTERVAL_S

    def _fetch(self, series: Series, country: str | None) -> list[Point]:
        body = get_json(
            self._client,
            self._limiter,
            URL.format(key=series.code),
            {"format": "jsondata", "lastNObservations": LATEST_PERIODS},
            label="ECB",
        )
        return _points(body)


def _points(body: Any) -> list[Point]:
    """SDMX-JSON: observation cell i of the one series is period i of the time list."""
    if not isinstance(body, dict) or not isinstance(body.get("dataSets"), list):
        raise ProviderError("ECB response is not SDMX-JSON")
    try:
        periods = body["structure"]["dimensions"]["observation"][0]["values"]
    except KeyError, IndexError, TypeError:
        raise ProviderError("ECB response has no time dimension") from None
    if not body["dataSets"]:
        raise ProviderError("ECB response has no data set")
    series = body["dataSets"][0].get("series", {})
    if not series:
        return []
    if len(series) != 1:
        raise ProviderError("ECB response has more than one series")
    observations = next(iter(series.values())).get("observations", {})
    points: list[Point] = []
    for index, cell in observations.items():
        value = number(cell[0]) if isinstance(cell, list) and cell else None
        position = int(index)
        if value is not None and position < len(periods):
            points.append(Point(str(periods[position]["id"]), value))
    return newest_first(points)
