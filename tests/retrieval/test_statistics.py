"""Official statistics (task 8.4): curated matching, parsing of real captured
responses (tests/retrieval/fixtures/stats), record text, and malformed responses."""

import json
from pathlib import Path
from typing import Any

import httpx
import pytest

from substantiate.domain.enums import SourceType
from substantiate.retrieval.providers.base import IntervalLimiter, ProviderError
from substantiate.retrieval.providers.ecb import EcbProvider
from substantiate.retrieval.providers.eurostat import EurostatProvider
from substantiate.retrieval.providers.statistics import countries_in
from substantiate.retrieval.providers.worldbank import WorldBankProvider

FIXTURES = Path(__file__).parent / "fixtures" / "stats"


def _fixture(name: str) -> Any:
    return json.loads((FIXTURES / name).read_text())


def _limiter() -> IntervalLimiter:
    return IntervalLimiter(0.0, clock=lambda: 0.0, sleep=lambda _: None)


def _client(routes: dict[str, Any]) -> tuple[httpx.Client, list[httpx.Request]]:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        for host, body in routes.items():
            if request.url.host == host:
                return httpx.Response(200, json=body)
        return httpx.Response(500)

    return httpx.Client(transport=httpx.MockTransport(handler)), seen


def test_countries_are_found_in_query_order() -> None:
    assert countries_in("inflation in Germany versus France") == ["DE", "FR"]
    assert countries_in("inflation in Japan") == ["JP"]
    assert countries_in("no country named here") == []


def test_world_bank_record_has_period_unit_and_value() -> None:
    client, seen = _client({"api.worldbank.org": _fixture("worldbank_gdp_de.json")})
    provider = WorldBankProvider(client, limiter=_limiter())

    (result,) = provider.search("What was GDP growth in Germany?")

    assert seen[0].url.path == "/v2/country/DE/indicator/NY.GDP.MKTP.KD.ZG"
    assert result.origin == "world_bank:NY.GDP.MKTP.KD.ZG:DE"
    assert result.source_type is SourceType.OFFICIAL_REPORT
    assert result.record_text == result.snippet
    assert result.record_text is not None
    assert "GDP growth (annual %) for Germany" in result.record_text
    assert "unit: percent per year" in result.record_text
    assert "2025: 0.2289421517" in result.record_text
    assert "annual" in result.record_text


def test_world_bank_needs_a_country_or_makes_no_request() -> None:
    client, seen = _client({"api.worldbank.org": _fixture("worldbank_gdp_de.json")})
    provider = WorldBankProvider(client, limiter=_limiter())

    assert provider.search("GDP growth") == []
    assert seen == []


def test_ecb_record_lists_latest_periods_with_unit() -> None:
    client, _ = _client({"data-api.ecb.europa.eu": _fixture("ecb_usd_eur.json")})
    provider = EcbProvider(client, limiter=_limiter())

    (result,) = provider.search("dollar rate")

    assert result.origin == "ecb:M.USD.EUR.SP00.A"
    assert result.record_text is not None
    assert "US dollar per euro, monthly average" in result.record_text
    assert "unit: USD per EUR" in result.record_text
    assert "2026-10: 1.12" in result.record_text
    assert "2026-11: 1.106" in result.record_text


def test_eurostat_record_for_an_eu_country() -> None:
    client, seen = _client({"ec.europa.eu": _fixture("eurostat_hicp_de.json")})
    provider = EurostatProvider(client, limiter=_limiter())

    (result,) = provider.search("inflation in Germany")

    assert seen[0].url.params["geo"] == "DE"
    assert seen[0].url.params["coicop"] == "CP00"
    assert result.origin == "eurostat:prc_hicp_manr:DE"
    assert result.record_text is not None
    assert "for Germany" in result.record_text
    assert "unit: percent, annual rate of change" in result.record_text


def test_eurostat_is_not_asked_about_a_non_eu_country() -> None:
    client, seen = _client({"ec.europa.eu": _fixture("eurostat_hicp_de.json")})
    provider = EurostatProvider(client, limiter=_limiter())

    assert provider.search("inflation in Japan") == []
    assert seen == []


def test_query_without_topic_words_searches_nothing() -> None:
    client, seen = _client({"data-api.ecb.europa.eu": _fixture("ecb_usd_eur.json")})
    provider = EcbProvider(client, limiter=_limiter())

    assert provider.search("hello there") == []
    assert seen == []


def test_blank_query_is_rejected() -> None:
    client, _ = _client({})
    with pytest.raises(ValueError):
        EcbProvider(client, limiter=_limiter()).search("   ")


def test_world_bank_error_message_is_a_provider_error() -> None:
    client, _ = _client({"api.worldbank.org": [{"message": [{"id": "120"}]}]})
    provider = WorldBankProvider(client, limiter=_limiter())

    with pytest.raises(ProviderError):
        provider.search("GDP growth Germany")


def test_ecb_without_sdmx_structure_is_a_provider_error() -> None:
    client, _ = _client({"data-api.ecb.europa.eu": {"dataSets": []}})
    provider = EcbProvider(client, limiter=_limiter())

    with pytest.raises(ProviderError):
        provider.search("dollar rate")


def test_eurostat_with_more_than_one_series_is_refused() -> None:
    body = _fixture("eurostat_hicp_de.json")
    body["size"] = [1, 1, 2, 1, 3]
    client, _ = _client({"ec.europa.eu": body})
    provider = EurostatProvider(client, limiter=_limiter())

    with pytest.raises(ProviderError):
        provider.search("inflation in Germany")
