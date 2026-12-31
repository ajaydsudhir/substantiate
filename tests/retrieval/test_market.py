"""Market-data connectors (task 8.3): ticker rule, disabled state, parsing, key safety.

Fixtures are written from each provider's documented response shape. The owner's live
check (phase 14) confirms them against the real APIs.
"""

import httpx
import pytest

from substantiate.domain.enums import SourceType
from substantiate.retrieval.providers.alpha_vantage import AlphaVantageProvider
from substantiate.retrieval.providers.base import IntervalLimiter, ProviderError
from substantiate.retrieval.providers.fmp import FmpProvider
from substantiate.retrieval.providers.market import tickers_in
from substantiate.retrieval.providers.polygon import PolygonProvider

KEY = "fakekey0123456789abcdefghijklmn"  # not a real key; fixtures only


def _limiter() -> IntervalLimiter:
    return IntervalLimiter(0.0, clock=lambda: 0.0, sleep=lambda _: None)


def _client(handler) -> httpx.Client:  # type: ignore[no-untyped-def]
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_only_capitalised_words_are_tickers() -> None:
    assert tickers_in("what is the price of AAPL and msft") == ["AAPL"]
    assert tickers_in("AAPL then AAPL and MSFT, GOOG, NVDA") == [
        "AAPL",
        "MSFT",
        "GOOG",
    ]
    assert tickers_in("the US CEO of IBM") == ["IBM"]
    assert tickers_in("no tickers here") == []


def test_disabled_provider_makes_no_request() -> None:
    calls: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return httpx.Response(200, json={})

    for provider in (
        AlphaVantageProvider(_client(handler), api_key=None),
        PolygonProvider(_client(handler), api_key="  "),
        FmpProvider(_client(handler), api_key=None),
    ):
        assert provider.enabled is False
        assert provider.search("AAPL price") == []
    assert calls == []


def test_blank_query_is_rejected() -> None:
    provider = FmpProvider(_client(lambda r: httpx.Response(200)), api_key=KEY)
    with pytest.raises(ValueError):
        provider.search("   ")


def test_alpha_vantage_parses_global_quote() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(
            200,
            json={
                "Global Quote": {
                    "01. symbol": "IBM",
                    "05. price": "187.45",
                    "07. latest trading day": "2026-12-30",
                }
            },
        )

    provider = AlphaVantageProvider(_client(handler), api_key=KEY, limiter=_limiter())
    (result,) = provider.search("IBM")
    assert seen[0].url.params["function"] == "GLOBAL_QUOTE"
    assert seen[0].url.params["symbol"] == "IBM"
    assert result.provider == "alpha_vantage"
    assert result.origin == "alpha_vantage:IBM"
    assert result.published_on is not None
    assert result.published_on.isoformat() == "2026-12-30"
    assert result.source_type is SourceType.OTHER
    assert "187.45" in result.title


def test_alpha_vantage_notice_is_an_error_without_the_key() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"Information": "rate limit reached"})

    provider = AlphaVantageProvider(_client(handler), api_key=KEY, limiter=_limiter())
    with pytest.raises(ProviderError) as raised:
        provider.search("IBM")
    assert KEY not in str(raised.value)


def test_polygon_parses_previous_day_bar() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(
            200,
            json={
                "status": "OK",
                "results": [{"c": 201.5, "t": 1798675200000, "v": 1000}],
            },
        )

    provider = PolygonProvider(_client(handler), api_key=KEY, limiter=_limiter())
    (result,) = provider.search("AAPL")
    assert seen[0].url.path == "/v2/aggs/ticker/AAPL/prev"
    assert seen[0].url.params["apiKey"] == KEY
    assert result.provider == "polygon"
    assert result.published_on is not None
    assert "201.5" in result.title


def test_polygon_empty_results_gives_no_result() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"status": "OK", "results": []})

    provider = PolygonProvider(_client(handler), api_key=KEY, limiter=_limiter())
    assert provider.search("AAPL") == []


def test_fmp_parses_stable_quote() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(
            200,
            json=[{"symbol": "MSFT", "price": 412.1, "timestamp": 1798675200}],
        )

    provider = FmpProvider(_client(handler), api_key=KEY, limiter=_limiter())
    (result,) = provider.search("MSFT")
    assert seen[0].url.path == "/stable/quote"
    assert seen[0].url.params["symbol"] == "MSFT"
    assert result.provider == "fmp"
    assert "412.1" in result.title


def test_fmp_error_body_is_not_a_quote_list() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"Error Message": "Invalid API KEY."})

    provider = FmpProvider(_client(handler), api_key=KEY, limiter=_limiter())
    with pytest.raises(ProviderError):
        provider.search("MSFT")


@pytest.mark.parametrize(
    "make",
    [
        lambda client: AlphaVantageProvider(client, api_key=KEY, limiter=_limiter()),
        lambda client: PolygonProvider(client, api_key=KEY, limiter=_limiter()),
        lambda client: FmpProvider(client, api_key=KEY, limiter=_limiter()),
    ],
)
def test_transport_failure_never_shows_the_key(make) -> None:  # type: ignore[no-untyped-def]
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError(f"refused: {request.url}")

    provider = make(_client(handler))
    with pytest.raises(ProviderError) as raised:
        provider.search("IBM")
    assert KEY not in str(raised.value)
    assert raised.value.__cause__ is None
    assert raised.value.__suppress_context__ is True


def test_http_error_status_is_named_without_body_or_key() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(403, text=f"bad key {KEY}")

    provider = PolygonProvider(_client(handler), api_key=KEY, limiter=_limiter())
    with pytest.raises(ProviderError) as raised:
        provider.search("AAPL")
    assert "HTTP 403" in str(raised.value)
    assert KEY not in str(raised.value)
