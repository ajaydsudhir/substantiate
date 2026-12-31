"""Patent connectors (task 8.15): EPO OPS and PatentsView.

Fixtures in tests/retrieval/fixtures/patents/ are built from the documented shapes (EPO
OPS v3.2 documentation 1.3.19; PatentsView PatentSearch reference), not live captures:
no EPO consumer key or PatentsView key was available. Tests use MockTransport only.
"""

import base64
import json
from pathlib import Path

import httpx
import pytest

from substantiate.domain.enums import SourceType
from substantiate.retrieval.providers.base import IntervalLimiter, ProviderError
from substantiate.retrieval.providers.epo_ops import EpoOpsProvider
from substantiate.retrieval.providers.patentsview import PatentsViewProvider

FIXTURES = Path(__file__).parent / "fixtures" / "patents"
KEY = "epo-consumer-key-value"
SECRET = "epo-consumer-secret-value"
TOKEN = "epo-bearer-token-value"
PV_KEY = "patentsview-test-key-value"


def _limiter() -> IntervalLimiter:
    return IntervalLimiter(0.0, clock=lambda: 0.0, sleep=lambda _: None)


class _Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def _epo_client(
    search_status: int = 200,
    token_status: int = 200,
    claims_status: int = 200,
    seen: list[httpx.Request] | None = None,
) -> httpx.Client:
    search_body = (FIXTURES / "epo_ops_biblio_documented.xml").read_bytes()
    claims_body = (FIXTURES / "epo_ops_claims_documented.xml").read_bytes()
    token_body = json.dumps(
        {"access_token": TOKEN, "expires_in": "1199", "status": "approved"}
    ).encode()

    def handle(request: httpx.Request) -> httpx.Response:
        if seen is not None:
            seen.append(request)
        if request.url.path.endswith("/auth/accesstoken"):
            return httpx.Response(token_status, content=token_body)
        if request.url.path.endswith("/claims"):
            return httpx.Response(claims_status, content=claims_body)
        return httpx.Response(search_status, content=search_body)

    return httpx.Client(transport=httpx.MockTransport(handle))


def _epo(client: httpx.Client, clock: _Clock | None = None) -> EpoOpsProvider:
    return EpoOpsProvider(
        client,
        consumer_key=KEY,
        consumer_secret=SECRET,
        clock=clock or _Clock(),
        limiter=_limiter(),
    )


def test_epo_token_request_uses_basic_auth_and_search_uses_bearer() -> None:
    seen: list[httpx.Request] = []
    _epo(_epo_client(seen=seen)).search("solar patent")
    token_request, search_request, claims_request = seen
    assert claims_request.url.path.endswith("/claims")
    expected = base64.b64encode(f"{KEY}:{SECRET}".encode()).decode()
    assert token_request.headers["Authorization"] == f"Basic {expected}"
    assert b"grant_type=client_credentials" in token_request.content
    assert search_request.headers["Authorization"] == f"Bearer {TOKEN}"
    assert search_request.headers["X-OPS-Range"] == "1-3"
    assert search_request.url.params["q"] == 'ti="solar"'
    assert KEY not in str(search_request.url)
    assert SECRET not in str(search_request.url)


def test_epo_records_have_number_title_and_applicant() -> None:
    results = _epo(_epo_client()).search("microlens patent")
    assert len(results) == 2
    first = results[0]
    assert first.title == (
        "EP/WO publication EP1000001A1: INJECTION MOLDED MICROLENSES FOR "
        "OPTICAL INTERCONNECTS"
    )
    assert first.source_type is SourceType.OFFICIAL_REPORT
    assert first.record_text is not None
    assert "Applicant: IBM [US]" in first.record_text


def test_epo_top_hit_carries_claim_one_from_the_claims_endpoint() -> None:
    seen: list[httpx.Request] = []
    results = _epo(_epo_client(seen=seen)).search("microlens patent")
    claims = [r for r in seen if r.url.path.endswith("/claims")]
    assert len(claims) == 1  # only the top hit
    assert claims[0].url.path.endswith(
        "/published-data/publication/epodoc/EP.1000001/claims"
    )
    assert claims[0].headers["Authorization"] == f"Bearer {TOKEN}"
    assert results[0].record_text is not None
    assert (
        "Claim 1: A microlens array for an optical interconnect"
        in results[0].record_text
    )
    assert results[1].record_text is not None
    assert "Claim 1:" not in results[1].record_text


def test_epo_failed_claims_call_keeps_the_bibliographic_record() -> None:
    results = _epo(_epo_client(claims_status=500)).search("microlens patent")
    assert len(results) == 2
    assert results[0].record_text is not None
    assert "Claim 1:" not in results[0].record_text


def test_epo_prefers_the_english_title() -> None:
    results = _epo(_epo_client()).search("solar patent")
    assert results[1].title.endswith("SOLAR CELL MODULE")


def test_epo_reuses_the_token_until_it_nears_expiry() -> None:
    seen: list[httpx.Request] = []
    clock = _Clock()
    provider = _epo(_epo_client(seen=seen), clock=clock)
    provider.search("solar patent")
    provider.search("solar patent")
    assert sum(r.url.path.endswith("/auth/accesstoken") for r in seen) == 1
    clock.now += 1199  # past expiry minus the 60 second margin
    provider.search("solar patent")
    assert sum(r.url.path.endswith("/auth/accesstoken") for r in seen) == 2


def test_epo_not_found_is_no_results() -> None:
    assert _epo(_epo_client(search_status=404)).search("solar patent") == []


def test_epo_token_failure_never_shows_the_secret() -> None:
    with pytest.raises(ProviderError) as caught:
        _epo(_epo_client(token_status=401)).search("solar patent")
    assert "HTTP 401" in str(caught.value)
    assert SECRET not in str(caught.value)


def test_epo_is_skipped_without_a_patent_word() -> None:
    seen: list[httpx.Request] = []
    assert _epo(_epo_client(seen=seen)).search("solar panels") == []
    assert seen == []


def test_epo_blank_credentials_are_rejected() -> None:
    with pytest.raises(ValueError):
        EpoOpsProvider(_epo_client(), consumer_key=" ", consumer_secret=SECRET)


def _pv_client(
    status: int = 200, seen: list[httpx.Request] | None = None
) -> httpx.Client:
    body = (FIXTURES / "patentsview_patents_documented.json").read_bytes()

    def handle(request: httpx.Request) -> httpx.Response:
        if seen is not None:
            seen.append(request)
        return httpx.Response(status, content=body)

    return httpx.Client(transport=httpx.MockTransport(handle))


def test_patentsview_sends_key_header_and_json_query() -> None:
    seen: list[httpx.Request] = []
    provider = PatentsViewProvider(
        _pv_client(seen=seen), api_key=PV_KEY, limiter=_limiter()
    )
    provider.search("solar patent")
    request = seen[0]
    assert request.headers["X-Api-Key"] == PV_KEY
    assert PV_KEY not in str(request.url)
    assert json.loads(request.url.params["q"]) == {
        "_text_any": {"patent_title": "solar"}
    }
    assert json.loads(request.url.params["o"]) == {"size": 3}


def test_patentsview_record_cites_licence_and_grant_date() -> None:
    results = PatentsViewProvider(
        _pv_client(), api_key=PV_KEY, limiter=_limiter()
    ).search("solar panel patent")
    assert [r.title for r in results] == [
        "US patent 11111111: Solar panel mounting bracket",
        "US patent 11222333: Flexible solar cell laminate",
    ]
    assert results[0].published_on is not None
    assert results[0].record_text is not None
    assert "CC BY 4.0" in results[0].record_text


def test_patentsview_error_never_shows_the_key() -> None:
    provider = PatentsViewProvider(
        _pv_client(status=403), api_key=PV_KEY, limiter=_limiter()
    )
    with pytest.raises(ProviderError) as caught:
        provider.search("solar patent")
    assert "HTTP 403" in str(caught.value)
    assert PV_KEY not in str(caught.value)


def test_patentsview_is_skipped_without_a_patent_word() -> None:
    seen: list[httpx.Request] = []
    provider = PatentsViewProvider(
        _pv_client(seen=seen), api_key=PV_KEY, limiter=_limiter()
    )
    assert provider.search("solar panels") == []
    assert seen == []


def test_patentsview_blank_key_is_rejected() -> None:
    with pytest.raises(ValueError):
        PatentsViewProvider(_pv_client(), api_key="  ")
