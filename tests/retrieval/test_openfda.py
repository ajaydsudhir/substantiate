"""openFDA (task 8.6): drug names from the query, label and adverse-event records.

Fixtures are real openFDA responses, captured 2026-12-31
(tests/retrieval/fixtures/clinical).
"""

import json
from pathlib import Path

import httpx
import pytest

from substantiate.domain.enums import SourceType
from substantiate.retrieval.providers.base import IntervalLimiter, ProviderError
from substantiate.retrieval.providers.openfda import (
    MAX_NAMES,
    OpenFdaProvider,
    drug_names,
)

FIXTURE = Path(__file__).parent / "fixtures" / "clinical"
KEY = "fakekey0123456789abcdefghijklmn"  # not a real key; fixtures only


def _limiter() -> IntervalLimiter:
    return IntervalLimiter(0.0, clock=lambda: 0.0, sleep=lambda _: None)


def _client(*, known: bool = True) -> tuple[httpx.Client, list[httpx.Request]]:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if request.url.path.endswith("/drug/label.json"):
            if not known:
                return httpx.Response(404, json={"error": {"code": "NOT_FOUND"}})
            return httpx.Response(
                200, content=(FIXTURE / "openfda_label.json").read_bytes()
            )
        if "count" in request.url.params:
            return httpx.Response(
                200, content=(FIXTURE / "openfda_count.json").read_bytes()
            )
        return httpx.Response(
            200, content=(FIXTURE / "openfda_event.json").read_bytes()
        )

    return httpx.Client(transport=httpx.MockTransport(handler)), seen


def test_drug_names_skip_common_words_and_are_capped() -> None:
    assert drug_names("What are the side effects of pembrolizumab?") == [
        "pembrolizumab"
    ]
    assert len(drug_names("aspirin ibuprofen naproxen warfarin")) == MAX_NAMES


def test_label_and_adverse_event_records_for_a_known_drug() -> None:
    client, _ = _client()
    results = OpenFdaProvider(client, limiter=_limiter()).search(
        "pembrolizumab side effects"
    )

    label, events = results
    assert label.source_type is SourceType.OFFICIAL_DOCUMENTATION
    assert label.record_text is not None
    assert "KEYTRUDA QLEX" in label.record_text
    assert "effective 20261016" in label.record_text
    assert "pembrolizumab" in label.record_text.lower()
    assert events.source_type is SourceType.OFFICIAL_REPORT
    assert events.record_text is not None
    assert "108563 reports" in events.record_text
    assert "MALIGNANT NEOPLASM PROGRESSION (12386)" in events.record_text
    assert "not that the drug caused it" in events.record_text


def test_unknown_drug_gives_no_records_and_no_event_calls() -> None:
    client, seen = _client(known=False)

    assert OpenFdaProvider(client, limiter=_limiter()).search("xyznotadrug") == []
    assert all(r.url.path.endswith("/drug/label.json") for r in seen)


def test_api_key_is_a_parameter_and_never_in_errors() -> None:
    client, seen = _client()
    OpenFdaProvider(client, api_key=KEY, limiter=_limiter()).search("pembrolizumab")
    assert all(r.url.params.get("api_key") == KEY for r in seen)

    def failing(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError(f"refused: {request.url}")

    broken = httpx.Client(transport=httpx.MockTransport(failing))
    with pytest.raises(ProviderError) as raised:
        OpenFdaProvider(broken, api_key=KEY, limiter=_limiter()).search("pembrolizumab")
    assert KEY not in str(raised.value)


def test_http_error_is_named_without_the_body() -> None:
    def server_error(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, text=f"echo {KEY}")

    client = httpx.Client(transport=httpx.MockTransport(server_error))
    with pytest.raises(ProviderError) as raised:
        OpenFdaProvider(client, api_key=KEY, limiter=_limiter()).search("pembrolizumab")
    assert "HTTP 500" in str(raised.value)
    assert KEY not in str(raised.value)


def test_results_that_are_not_a_list_are_a_provider_error() -> None:
    def malformed(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"results": {"not": "a list"}})

    client = httpx.Client(transport=httpx.MockTransport(malformed))
    with pytest.raises(ProviderError):
        OpenFdaProvider(client, limiter=_limiter()).search("pembrolizumab")


def test_blank_query_is_rejected() -> None:
    client, _ = _client()
    with pytest.raises(ValueError):
        OpenFdaProvider(client, limiter=_limiter()).search("  ")


def test_fixture_is_valid_json() -> None:
    json.loads((FIXTURE / "openfda_count.json").read_text())
