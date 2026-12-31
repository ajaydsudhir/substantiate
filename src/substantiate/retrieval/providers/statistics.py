"""Official statistics (task 8.4): curated series, keyless, stored as records.

A query is matched to a curated series by topic words ("inflation", "dollar"). A
series that needs a country also needs a country name in the query ("Germany").
Series outside the curated list are not searched: the list is the coverage. This
keeps calls small, avoids bulk downloads that the terms forbid (ADR 0026), and makes
every match reviewable.

Each result is one record: the latest periods of one series, each with its unit and
frequency. A value is never stored without its period and unit.
"""

import re
from collections.abc import Callable
from dataclasses import dataclass

import httpx

from substantiate.domain.enums import SourceType
from substantiate.retrieval.interfaces import SearchResult
from substantiate.retrieval.providers.base import IntervalLimiter

LATEST_PERIODS = 3
MAX_RESULTS = 6
COUNTRIES: dict[str, str] = {
    "germany": "DE",
    "france": "FR",
    "italy": "IT",
    "spain": "ES",
    "united kingdom": "GB",
    "united states": "US",
    "china": "CN",
    "japan": "JP",
    "india": "IN",
    "brazil": "BR",
}
COUNTRY_NAMES: dict[str, str] = {code: name.title() for name, code in COUNTRIES.items()}


@dataclass(frozen=True)
class Series:
    provider: str
    code: str
    title: str
    topics: frozenset[str]
    unit: str
    frequency: str
    needs_country: bool
    source: str  # the publisher's name, as shown in the record
    url: str


@dataclass(frozen=True)
class Point:
    period: str
    value: float


def countries_in(query: str) -> list[str]:
    """ISO codes of the countries named in the query, in order of appearance."""
    lowered = query.lower()
    found = sorted(
        (
            (lowered.find(name), code)
            for name, code in COUNTRIES.items()
            if name in lowered
        ),
    )
    return [code for _, code in found]


def matched(query: str, catalogue: tuple[Series, ...]) -> list[Series]:
    words = set(re.findall(r"[a-z]+", query.lower()))
    return [series for series in catalogue if series.topics & words]


def record_text(series: Series, country: str | None, points: list[Point]) -> str:
    subject = series.title
    if country is not None:
        subject += f" for {COUNTRY_NAMES[country]}"
    values = "; ".join(f"{point.period}: {point.value:.10g}" for point in points)
    return (
        f"{subject}. Latest {len(points)} periods, newest first ({series.frequency}, "
        f"unit: {series.unit}): {values}. Source: {series.source}."
    )


def search_series(
    query: str,
    catalogue: tuple[Series, ...],
    fetch: Callable[[Series, str | None], list[Point]],
    *,
    only: str | None = None,
) -> list[SearchResult]:
    """Records for the matched series. `only` names one series to read instead,
    chosen by the model when no topic word matched (see agents/series_choice.py)."""
    if not query.strip():
        raise ValueError("query must not be blank")
    countries = countries_in(query)
    candidates = (
        [series for series in catalogue if series.code == only]
        if only is not None
        else matched(query, catalogue)
    )
    results: list[SearchResult] = []
    for series in candidates:
        targets: list[str | None] = list(countries) if series.needs_country else [None]
        for country in targets:
            if len(results) >= MAX_RESULTS:
                return results
            points = fetch(series, country)
            if not points:
                continue
            origin = f"{series.provider}:{series.code}" + (
                f":{country}" if country else ""
            )
            text = record_text(series, country, points)
            results.append(
                SearchResult(
                    provider=series.provider,
                    title=f"{series.title} ({series.source})",
                    url=series.url,
                    origin=origin,
                    source_type=SourceType.OFFICIAL_REPORT,
                    published_on=None,
                    snippet=text,
                    record_text=text,
                )
            )
    return results


def newest_first(points: list[Point]) -> list[Point]:
    return sorted(points, key=lambda point: point.period, reverse=True)[:LATEST_PERIODS]


class CuratedProvider:
    """Base of the official-statistics connectors: keyless, one curated catalogue.

    A subclass sets `name`, `catalogue`, `interval_s` and `_fetch`.
    """

    name: str
    catalogue: tuple[Series, ...]
    interval_s: float

    def __init__(
        self,
        client: httpx.Client,
        *,
        limiter: IntervalLimiter | None = None,
    ) -> None:
        self._client = client
        self._limiter = limiter or IntervalLimiter(self.interval_s)

    def _fetch(self, series: Series, country: str | None) -> list[Point]:
        raise NotImplementedError

    def search(self, query: str) -> list[SearchResult]:
        return search_series(query, self.catalogue, self._fetch)

    def matches(self, query: str) -> bool:
        return bool(matched(query, self.catalogue))

    def options(self) -> tuple[tuple[str, str], ...]:
        """(code, title) of every curated series, for the model's choice."""
        return tuple((series.code, series.title) for series in self.catalogue)

    def search_chosen(self, query: str, code: str) -> list[SearchResult]:
        return search_series(query, self.catalogue, self._fetch, only=code)
