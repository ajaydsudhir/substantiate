"""MLB Stats API: finished MLB games in the last 7 days. Keyless.

Terms (MLBAM copyright page, gdx.mlb.com/components/copyright.txt, read 2026-12-31):
"Only individual, non-commercial, non-bulk use of the Materials is permitted", and
commercial use needs MLBAM's written authorisation. The page names no attribution rule.
The statsapi.mlb.com API is not named on the page, so its own terms were NOT verified.
Licence to be verified by the owner before public use. Records cite MLB Stats API.

Search runs only when the query names MLB or baseball.
"""

import re
from datetime import date, timedelta
from typing import Any

import httpx

from substantiate.domain.enums import SourceType
from substantiate.retrieval.interfaces import SearchResult
from substantiate.retrieval.providers.base import IntervalLimiter, ProviderError
from substantiate.retrieval.providers.market import get_json

API = "https://statsapi.mlb.com/api/v1/schedule"
INTERVAL_S = 1.0
WINDOW_DAYS = 7
MAX_RESULTS = 3
_TRIGGER = re.compile(r"\b(mlb|baseball)\b", re.IGNORECASE)


class MlbStatsProvider:
    name = "mlb_stats"

    def __init__(
        self,
        client: httpx.Client,
        *,
        today: date | None = None,
        limiter: IntervalLimiter | None = None,
    ) -> None:
        self._client = client
        self._today = today or date.today()
        self._limiter = limiter or IntervalLimiter(INTERVAL_S)

    def search(self, query: str) -> list[SearchResult]:
        if not _TRIGGER.search(query):
            return []
        body = get_json(
            self._client,
            self._limiter,
            API,
            {
                "sportId": 1,
                "startDate": (self._today - timedelta(days=WINDOW_DAYS)).isoformat(),
                "endDate": self._today.isoformat(),
            },
            label="MLB Stats API",
        )
        return _games(body)


def _games(body: Any) -> list[SearchResult]:
    if not isinstance(body, dict) or not isinstance(body.get("dates"), list):
        raise ProviderError("MLB Stats API response has no dates list")
    games = [
        g for d in body["dates"] if isinstance(d, dict) for g in d.get("games", [])
    ]
    final = [g for g in games if _final(g)]
    final.sort(key=lambda g: str(g.get("gameDate", "")), reverse=True)
    return [_result(g) for g in final[:MAX_RESULTS]]


def _final(game: Any) -> bool:
    status = game.get("status") if isinstance(game, dict) else None
    teams = game.get("teams") if isinstance(game, dict) else None
    return (
        isinstance(status, dict)
        and status.get("abstractGameState") == "Final"
        and isinstance(teams, dict)
        and isinstance(teams.get("home", {}).get("score"), int)
        and isinstance(teams.get("away", {}).get("score"), int)
    )


def _result(game: dict[str, Any]) -> SearchResult:
    home = game["teams"]["home"]
    away = game["teams"]["away"]
    home_name = home["team"]["name"]
    away_name = away["team"]["name"]
    day = str(game.get("officialDate", ""))
    url = f"https://www.mlb.com/gameday/{game.get('gamePk', '')}"
    text = (
        f"MLB {day}: {away_name} {away['score']} at {home_name} "
        f"{home['score']} (final). "
        "Source: MLB Stats API, statsapi.mlb.com. Licence not verified; "
        "see the provider notes."
    )
    return SearchResult(
        provider=MlbStatsProvider.name,
        title=f"MLB: {away_name} at {home_name} ({day})",
        url=url,
        origin=f"mlb_stats:{game.get('gamePk', '?')}",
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
