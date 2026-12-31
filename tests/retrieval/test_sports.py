"""Sports connectors (task 8.14): football-data.org, MLB Stats API, BALLDONTLIE NBA.

MLB fixture is a live capture (trimmed to 4 final games). The football and NBA fixtures
use the documented JSON shape, not live captures: their keys were not available. Tests
use MockTransport and never reach the network.
"""

from datetime import date
from pathlib import Path

import httpx
import pytest

from substantiate.domain.enums import SourceType
from substantiate.retrieval.providers.base import IntervalLimiter, ProviderError
from substantiate.retrieval.providers.football_data import (
    FootballDataProvider,
    leagues_in,
)
from substantiate.retrieval.providers.mlb_stats import MlbStatsProvider
from substantiate.retrieval.providers.nba_balldontlie import BalldontlieNbaProvider

FIXTURES = Path(__file__).parent / "fixtures" / "sports"
TODAY = date(2026, 8, 2)
TOKEN = "football-test-token-value"
KEY = "balldontlie-test-key-value"


def _limiter() -> IntervalLimiter:
    return IntervalLimiter(0.0, clock=lambda: 0.0, sleep=lambda _: None)


def _client(
    body: bytes, status: int = 200, seen: list[httpx.Request] | None = None
) -> httpx.Client:
    def handle(request: httpx.Request) -> httpx.Response:
        if seen is not None:
            seen.append(request)
        return httpx.Response(status, content=body)

    return httpx.Client(transport=httpx.MockTransport(handle))


# MLB -------------------------------------------------------------------------------


def test_mlb_records_final_games_with_scores_and_date() -> None:
    body = (FIXTURES / "mlb_schedule_final_trimmed.json").read_bytes()
    results = MlbStatsProvider(_client(body), today=TODAY, limiter=_limiter()).search(
        "MLB results"
    )
    assert len(results) == 3
    assert results[0].source_type is SourceType.OFFICIAL_REPORT
    assert results[0].published_on is not None
    assert results[0].record_text is not None
    assert "(final)" in results[0].record_text
    assert "Licence not verified" in results[0].record_text


def test_mlb_skipped_without_its_trigger_word() -> None:
    seen: list[httpx.Request] = []
    body = (FIXTURES / "mlb_schedule_final_trimmed.json").read_bytes()
    provider = MlbStatsProvider(
        _client(body, seen=seen), today=TODAY, limiter=_limiter()
    )
    assert provider.search("football results") == []
    assert seen == []


def test_mlb_unexpected_shape_is_a_provider_error() -> None:
    with pytest.raises(ProviderError, match="no dates list"):
        MlbStatsProvider(_client(b"{}"), today=TODAY, limiter=_limiter()).search("mlb")


# Football --------------------------------------------------------------------------


def test_football_sends_token_header_and_finished_window() -> None:
    seen: list[httpx.Request] = []
    body = (FIXTURES / "football_data_matches_documented.json").read_bytes()
    provider = FootballDataProvider(
        _client(body, seen=seen), token=TOKEN, today=TODAY, limiter=_limiter()
    )
    results = provider.search("premier league results")
    assert seen[0].headers["X-Auth-Token"] == TOKEN
    assert TOKEN not in str(seen[0].url)
    assert seen[0].url.params["status"] == "FINISHED"
    assert seen[0].url.params["dateTo"] == "2026-08-02"
    assert seen[0].url.params["dateFrom"] == "2026-07-19"
    assert len(results) == 2
    assert results[0].title == "Premier League: Arsenal FC vs Chelsea FC (2026-12-27)"
    assert results[0].record_text is not None
    assert "Arsenal FC 2 - 1 Chelsea FC" in results[0].record_text


def test_football_needs_a_known_league() -> None:
    seen: list[httpx.Request] = []
    body = (FIXTURES / "football_data_matches_documented.json").read_bytes()
    provider = FootballDataProvider(
        _client(body, seen=seen), token=TOKEN, today=TODAY, limiter=_limiter()
    )
    assert provider.search("football scores") == []
    assert seen == []
    assert leagues_in("bundesliga and la liga") == [
        ("PD", "La Liga"),
        ("BL1", "Bundesliga"),
    ]


def test_football_error_never_contains_the_token() -> None:
    provider = FootballDataProvider(
        _client(b'{"message":"no"}', status=403),
        token=TOKEN,
        today=TODAY,
        limiter=_limiter(),
    )
    with pytest.raises(ProviderError) as caught:
        provider.search("premier league")
    assert "HTTP 403" in str(caught.value)
    assert TOKEN not in str(caught.value)


def test_football_blank_token_is_rejected() -> None:
    with pytest.raises(ValueError):
        FootballDataProvider(_client(b"{}"), token=" ")


# NBA -------------------------------------------------------------------------------


def test_nba_sends_key_header_and_date_list() -> None:
    seen: list[httpx.Request] = []
    body = (FIXTURES / "balldontlie_games_documented.json").read_bytes()
    provider = BalldontlieNbaProvider(
        _client(body, seen=seen), api_key=KEY, today=TODAY, limiter=_limiter()
    )
    results = provider.search("NBA final scores")
    assert seen[0].headers["Authorization"] == KEY
    assert KEY not in str(seen[0].url)
    assert len(seen[0].url.params.get_list("dates[]")) == 8
    assert len(results) == 1
    assert results[0].title == "NBA: Boston Celtics at Los Angeles Lakers (2026-12-28)"


def test_nba_skips_games_that_are_not_final() -> None:
    body = (
        b'{"data":[{"date":"2026-08-01","status":"7:00 pm ET",'
        b'"status_state":"scheduled","home_team":{"full_name":"A"},'
        b'"visitor_team":{"full_name":"B"},"home_team_score":0,'
        b'"visitor_team_score":0}]}'
    )
    provider = BalldontlieNbaProvider(
        _client(body), api_key=KEY, today=TODAY, limiter=_limiter()
    )
    assert provider.search("basketball") == []


def test_nba_error_never_contains_the_key() -> None:
    provider = BalldontlieNbaProvider(
        _client(b"Unauthorized", status=401),
        api_key=KEY,
        today=TODAY,
        limiter=_limiter(),
    )
    with pytest.raises(ProviderError) as caught:
        provider.search("nba")
    assert "HTTP 401" in str(caught.value)
    assert KEY not in str(caught.value)


def test_nba_blank_key_is_rejected() -> None:
    with pytest.raises(ValueError):
        BalldontlieNbaProvider(_client(b"{}"), api_key="")
