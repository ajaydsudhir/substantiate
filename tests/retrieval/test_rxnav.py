"""RxNav (task 8.7): RxNorm concept records from live-captured responses.

Fixtures captured 2026-12-31 (tests/retrieval/fixtures/health).
"""

import json
from pathlib import Path

import httpx
import pytest

from substantiate.domain.enums import SourceType
from substantiate.retrieval.providers.base import IntervalLimiter, ProviderError
from substantiate.retrieval.providers.rxnav import RxNavProvider

FIXTURE = Path(__file__).parent / "fixtures" / "health"


def _limiter() -> IntervalLimiter:
    return IntervalLimiter(0.0, clock=lambda: 0.0, sleep=lambda _: None)


def _client(status: int = 200) -> tuple[httpx.Client, list[httpx.Request]]:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if status != 200:
            return httpx.Response(status, text="error")
        if request.url.path.endswith("/rxcui.json"):
            return httpx.Response(
                200, content=(FIXTURE / "rxnav_rxcui_aspirin.json").read_bytes()
            )
        return httpx.Response(
            200, content=(FIXTURE / "rxnav_properties_1191.json").read_bytes()
        )

    return httpx.Client(transport=httpx.MockTransport(handler)), seen


def test_record_cites_rxcui_name_and_term_type() -> None:
    client, _ = _client()
    results = RxNavProvider(client, limiter=_limiter()).search("aspirin side effects")
    assert len(results) == 1
    record = results[0]
    assert record.source_type is SourceType.OFFICIAL_DOCUMENTATION
    assert record.record_text is not None
    assert "aspirin (RXCUI 1191, term type IN)" in record.record_text
    assert "Source: RxNorm, National Library of Medicine" in record.record_text


def test_no_match_gives_no_record() -> None:
    client = httpx.Client(
        transport=httpx.MockTransport(
            lambda _: httpx.Response(200, json={"idGroup": {"rxnormId": None}})
        )
    )
    assert RxNavProvider(client, limiter=_limiter()).search("xyznotadrug") == []


def test_http_error_is_named_without_the_url() -> None:
    client, _ = _client(status=500)
    with pytest.raises(ProviderError, match="HTTP 500") as error:
        RxNavProvider(client, limiter=_limiter()).search("aspirin")
    assert "rxnav.nlm.nih.gov" not in str(error.value)


def test_non_json_response_is_a_provider_error() -> None:
    client = httpx.Client(
        transport=httpx.MockTransport(lambda _: httpx.Response(200, text="<html>"))
    )
    with pytest.raises(ProviderError, match="not JSON"):
        RxNavProvider(client, limiter=_limiter()).search("aspirin")


def test_blank_query_is_rejected() -> None:
    client, _ = _client()
    with pytest.raises(ValueError):
        RxNavProvider(client, limiter=_limiter()).search("   ")


def test_fixture_is_valid_json() -> None:
    body = json.loads((FIXTURE / "rxnav_rxcui_aspirin.json").read_text())
    assert body["idGroup"]["rxnormId"][0] == "1191"
