"""Geocoding (task 8.18) and alternative web search (task 8.19).

Nominatim, Brave and Exa bodies are the documented shape, not live captures: this
environment has no Brave or Exa key, and Nominatim refused the placeholder contact with
HTTP 403. Tests use MockTransport and never reach the network.
"""

import json

import httpx
import pytest

from substantiate.domain.enums import SourceType
from substantiate.retrieval.providers.base import (
    CreditCap,
    CreditCapExceeded,
    IntervalLimiter,
    ProviderError,
)
from substantiate.retrieval.providers.brave import BraveProvider
from substantiate.retrieval.providers.exa import ExaProvider
from substantiate.retrieval.providers.nominatim import NominatimProvider

CONTACT = "ops@example.invalid"
PLACE_BODY = json.dumps(
    [
        {
            "place_id": 1,
            "lat": "51.5073219",
            "lon": "-0.1276474",
            "display_name": "London, Greater London, England, United Kingdom",
            "osm_type": "relation",
            "osm_id": 65606,
            "class": "boundary",
            "type": "administrative",
        }
    ]
).encode()


def _limiter(sleeps: list[float] | None = None) -> IntervalLimiter:
    """A 1 s limiter on a fake clock; `sleeps` records each wait it asks for."""
    now = [0.0]

    def sleep(seconds: float) -> None:
        if sleeps is not None:
            sleeps.append(seconds)
        now[0] += seconds

    return IntervalLimiter(1.0, clock=lambda: now[0], sleep=sleep)


def _client(body: bytes, status: int = 200, seen: list[httpx.Request] | None = None):
    def handle(request: httpx.Request) -> httpx.Response:
        if seen is not None:
            seen.append(request)
        return httpx.Response(status, content=body)

    return httpx.Client(transport=httpx.MockTransport(handle))


# Nominatim ------------------------------------------------------------------------


def test_nominatim_sends_identifying_user_agent_and_extracts_place() -> None:
    seen: list[httpx.Request] = []
    provider = NominatimProvider(
        _client(PLACE_BODY, seen=seen), contact=CONTACT, limiter=_limiter()
    )
    results = provider.search("where is London?")
    assert seen[0].url.params["q"] == "London"
    assert seen[0].headers["User-Agent"] == f"Substantiate/1.0 ({CONTACT})"
    assert results[0].source_type is SourceType.OTHER
    assert results[0].url == "https://www.openstreetmap.org/relation/65606"
    assert "latitude 51.5073219" in (results[0].record_text or "")
    assert "ODbL" in (results[0].record_text or "")


def test_nominatim_caches_repeat_places_and_spaces_requests_one_second_apart() -> None:
    seen: list[httpx.Request] = []
    sleeps: list[float] = []
    provider = NominatimProvider(
        _client(PLACE_BODY, seen=seen), contact=CONTACT, limiter=_limiter(sleeps)
    )
    provider.search("where is London")
    provider.search("location of london")  # same place, different wording
    assert len(seen) == 1, "a cached place makes no second request"

    provider.search("where is Paris")
    assert len(seen) == 2
    assert sleeps == [pytest.approx(1.0)], "the second request waits one full second"


def test_nominatim_makes_no_request_without_an_extractable_place() -> None:
    seen: list[httpx.Request] = []
    provider = NominatimProvider(_client(PLACE_BODY, seen=seen), contact=CONTACT)
    assert provider.search("what is the boiling point of water") == []
    assert seen == []


def test_nominatim_needs_a_contact() -> None:
    with pytest.raises(ValueError, match="contact identifier"):
        NominatimProvider(httpx.Client(), contact="   ")


# Brave ----------------------------------------------------------------------------

BRAVE_BODY = json.dumps(
    {
        "web": {
            "results": [
                {
                    "title": "Solar power",
                    "url": "https://example.org/solar",
                    "description": "Solar energy basics.",
                },
                {"title": "no url"},
            ]
        }
    }
).encode()


def test_brave_sends_token_in_header_and_maps_results() -> None:
    seen: list[httpx.Request] = []
    provider = BraveProvider(
        _client(BRAVE_BODY, seen=seen),
        api_key="brave-test-key",
        cap=CreditCap(5),
        limiter=_limiter(),
    )
    results = provider.search("solar power")
    assert seen[0].headers["X-Subscription-Token"] == "brave-test-key"
    assert "brave-test-key" not in str(seen[0].url)
    assert [r.url for r in results] == ["https://example.org/solar"]
    assert results[0].provider == "brave"


def test_brave_charges_the_cap_before_each_call() -> None:
    provider = BraveProvider(
        _client(BRAVE_BODY), api_key="k", cap=CreditCap(1), limiter=_limiter()
    )
    provider.search("first")
    with pytest.raises(CreditCapExceeded):
        provider.search("second")


def test_brave_without_web_block_is_an_empty_answer() -> None:
    provider = BraveProvider(
        _client(b"{}"), api_key="k", cap=CreditCap(5), limiter=_limiter()
    )
    assert provider.search("nothing matches") == []


def test_brave_has_no_image_search() -> None:
    provider = BraveProvider(_client(b"{}"), api_key="k", cap=CreditCap(5))
    assert provider.search_images("cats") == []


# Exa ------------------------------------------------------------------------------

EXA_BODY = json.dumps(
    {
        "results": [
            {
                "title": "Wind turbines",
                "url": "https://example.org/wind",
                "text": "Wind turbines convert kinetic energy.",
            }
        ]
    }
).encode()


def test_exa_posts_key_in_header_and_text_as_snippet() -> None:
    seen: list[httpx.Request] = []
    provider = ExaProvider(
        _client(EXA_BODY, seen=seen),
        api_key="exa-test-key",
        cap=CreditCap(5),
        limiter=_limiter(),
    )
    results = provider.search("wind energy")
    assert seen[0].method == "POST"
    assert seen[0].headers["x-api-key"] == "exa-test-key"
    assert "exa-test-key" not in str(seen[0].url)
    body = json.loads(seen[0].content)
    assert body["query"] == "wind energy"
    assert results[0].snippet.startswith("Wind turbines")


def test_exa_http_error_names_status_only() -> None:
    provider = ExaProvider(
        _client(b"{}", status=401), api_key="k", cap=CreditCap(5), limiter=_limiter()
    )
    with pytest.raises(ProviderError) as raised:
        provider.search("wind")
    assert str(raised.value) == "Exa returned HTTP 401"


@pytest.mark.parametrize("key", ["", "   "])
def test_blank_web_keys_are_refused(key: str) -> None:
    with pytest.raises(ValueError):
        BraveProvider(httpx.Client(), api_key=key, cap=CreditCap(1))
    with pytest.raises(ValueError):
        ExaProvider(httpx.Client(), api_key=key, cap=CreditCap(1))
