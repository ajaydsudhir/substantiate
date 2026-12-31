"""football-data.org: finished football matches for a named top league. Needs a token.

Terms (docs.football-data.org policies, read 2026-12-31): rate limits are 10 requests
per minute for registered free-plan clients. The token is sent as the header
X-Auth-Token; without it, competition data returns 403. The 2018 terms page asks users
to credit football-data.org. The current licence and commercial-use rules were NOT
verified: the registration terms page returned 404. Records cite football-data.org.
Owner to verify before public use.

Search runs only when the query names a league in LEAGUES. Matches are the newest
finished ones in the last 14 days.
"""

from datetime import date, timedelta
from typing import Any

import httpx

from substantiate.domain.enums import SourceType
from substantiate.retrieval.interfaces import SearchResult
from substantiate.retrieval.providers.base import IntervalLimiter, ProviderError
from substantiate.retrieval.providers.market import get_json

API = "https://api.football-data.org/v4/competitions/{code}/matches"
INTERVAL_S = 6.0  # 10 requests per minute on the free plan
WINDOW_DAYS = 14
MAX_RESULTS = 3
LEAGUES: dict[str, tuple[str, str]] = {
    "premier league": ("PL", "Premier League"),
    "la liga": ("PD", "La Liga"),
    "bundesliga": ("BL1", "Bundesliga"),
    "serie a": ("SA", "Serie A"),
    "ligue 1": ("FL1", "Ligue 1"),
}


def leagues_in(query: str) -> list[tuple[str, str]]:
    lowered = query.lower()
    return [spec for name, spec in LEAGUES.items() if name in lowered]


class FootballDataProvider:
    name = "football_data"

    def __init__(
        self,
        client: httpx.Client,
        *,
        token: str,
        today: date | None = None,
        limiter: IntervalLimiter | None = None,
    ) -> None:
        if not token.strip():
            raise ValueError("football-data.org needs a token")
        self._client = client
        self._token = token
        self._today = today or date.today()
        self._limiter = limiter or IntervalLimiter(INTERVAL_S)

    def search(self, query: str) -> list[SearchResult]:
        results: list[SearchResult] = []
        for code, league in leagues_in(query):
            body = get_json(
                self._client,
                self._limiter,
                API.format(code=code),
                {
                    "status": "FINISHED",
                    "dateFrom": (self._today - timedelta(days=WINDOW_DAYS)).isoformat(),
                    "dateTo": self._today.isoformat(),
                },
                label="football-data.org",
                headers={"X-Auth-Token": self._token},
            )
            results.extend(_matches(body, league))
        return results


def _matches(body: Any, league: str) -> list[SearchResult]:
    if not isinstance(body, dict) or not isinstance(body.get("matches"), list):
        raise ProviderError("football-data.org response has no matches list")
    rows = [m for m in body["matches"] if isinstance(m, dict)]
    rows.sort(key=lambda m: str(m.get("utcDate", "")), reverse=True)
    return [_result(m, league) for m in rows[:MAX_RESULTS] if _valid(m)]


def _valid(match: dict[str, Any]) -> bool:
    score = match.get("score")
    full = score.get("fullTime") if isinstance(score, dict) else None
    return (
        isinstance(match.get("homeTeam"), dict)
        and isinstance(match.get("awayTeam"), dict)
        and isinstance(full, dict)
        and isinstance(full.get("home"), int)
        and isinstance(full.get("away"), int)
    )


def _result(match: dict[str, Any], league: str) -> SearchResult:
    home = match["homeTeam"].get("name") or "home"
    away = match["awayTeam"].get("name") or "away"
    full = match["score"]["fullTime"]
    day = str(match.get("utcDate", ""))[:10]
    url = "https://www.football-data.org/"
    text = (
        f"{league} {day}: {home} {full['home']} - {full['away']} {away} (full time). "
        f"Source: football-data.org, {url}. Licence not verified; cite the provider."
    )
    return SearchResult(
        provider=FootballDataProvider.name,
        title=f"{league}: {home} vs {away} ({day})",
        url=url,
        origin=f"football_data:{match.get('id', '?')}",
        source_type=SourceType.OFFICIAL_REPORT,
        published_on=_day(day),
        snippet=text[:500],
        record_text=text,
    )


def _day(value: str) -> date | None:
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None
