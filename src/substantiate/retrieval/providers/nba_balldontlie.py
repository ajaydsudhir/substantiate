"""NBA results from BALLDONTLIE: finished games in the last 7 days. Needs a key.

Terms and limits (docs.balldontlie.io and the pricing table, read 2026-12-31): the
Authorization header carries the key. Free plan: 5 requests per minute, basic endpoints
for one sport. The provider's terms of service were NOT found in search results, so
licence and commercial-use rules are UNVERIFIED. Owner to verify before public use.
Records cite BALLDONTLIE.

Search runs only when the query names the NBA or basketball.
"""

import re
from datetime import date, timedelta
from typing import Any

import httpx

from substantiate.domain.enums import SourceType
from substantiate.retrieval.interfaces import SearchResult
from substantiate.retrieval.providers.base import IntervalLimiter, ProviderError
from substantiate.retrieval.providers.market import get_json

API = "https://api.balldontlie.io/v1/games"
INTERVAL_S = 12.0  # 5 requests per minute on the free plan
WINDOW_DAYS = 7
MAX_RESULTS = 3
_TRIGGER = re.compile(r"\b(nba|basketball)\b", re.IGNORECASE)


class BalldontlieNbaProvider:
    name = "nba_balldontlie"

    def __init__(
        self,
        client: httpx.Client,
        *,
        api_key: str,
        today: date | None = None,
        limiter: IntervalLimiter | None = None,
    ) -> None:
        if not api_key.strip():
            raise ValueError("BALLDONTLIE needs an API key")
        self._client = client
        self._key = api_key
        self._today = today or date.today()
        self._limiter = limiter or IntervalLimiter(INTERVAL_S)

    def search(self, query: str) -> list[SearchResult]:
        if not _TRIGGER.search(query):
            return []
        days = [
            (self._today - timedelta(days=n)).isoformat()
            for n in range(WINDOW_DAYS + 1)
        ]
        body = get_json(
            self._client,
            self._limiter,
            API,
            {"dates[]": days},
            label="BALLDONTLIE",
            headers={"Authorization": self._key},
        )
        return _games(body)


def _games(body: Any) -> list[SearchResult]:
    if not isinstance(body, dict) or not isinstance(body.get("data"), list):
        raise ProviderError("BALLDONTLIE response has no data list")
    final = [g for g in body["data"] if isinstance(g, dict) and _final(g)]
    final.sort(key=lambda g: str(g.get("date", "")), reverse=True)
    return [_result(g) for g in final[:MAX_RESULTS]]


def _final(game: dict[str, Any]) -> bool:
    return (
        game.get("status_state") == "final"
        and isinstance(game.get("home_team"), dict)
        and isinstance(game.get("visitor_team"), dict)
        and isinstance(game.get("home_team_score"), int)
        and isinstance(game.get("visitor_team_score"), int)
    )


def _result(game: dict[str, Any]) -> SearchResult:
    home = game["home_team"].get("full_name") or "home"
    away = game["visitor_team"].get("full_name") or "visitor"
    day = str(game.get("date", ""))[:10]
    url = "https://www.balldontlie.io/"
    text = (
        f"NBA {day}: {away} {game['visitor_team_score']} at {home} "
        f"{game['home_team_score']} (final). Source: BALLDONTLIE, {url}. "
        "Licence not verified; cite the provider."
    )
    return SearchResult(
        provider=BalldontlieNbaProvider.name,
        title=f"NBA: {away} at {home} ({day})",
        url=url,
        origin=f"nba_balldontlie:{game.get('id', '?')}",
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
