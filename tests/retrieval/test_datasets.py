"""Dataset connectors (task 8.16): Hugging Face, Zenodo, Kaggle.

Hugging Face and Zenodo fixtures are live captures trimmed to two items. The Kaggle
body is the documented list shape, NOT a live capture (no credentials here). Tests use
MockTransport and never reach the network.
"""

import base64
import json
from pathlib import Path

import httpx
import pytest

from substantiate.domain.enums import SourceType
from substantiate.retrieval.providers.base import IntervalLimiter, ProviderError
from substantiate.retrieval.providers.hf_datasets import HuggingFaceProvider
from substantiate.retrieval.providers.kaggle import KaggleProvider
from substantiate.retrieval.providers.zenodo import ZenodoProvider

FIXTURES = Path(__file__).parent / "fixtures" / "datasets_news"
SECRET = "kaggle-test-key-value"


def _limiter() -> IntervalLimiter:
    return IntervalLimiter(0.0, clock=lambda: 0.0, sleep=lambda _: None)


def _routes(
    routes: dict[str, tuple[int, bytes]], seen: list[httpx.Request]
) -> httpx.Client:
    def handle(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        for prefix, (status, body) in routes.items():
            if request.url.path.startswith(prefix):
                return httpx.Response(status, content=body)
        return httpx.Response(404, content=b"{}")

    return httpx.Client(transport=httpx.MockTransport(handle))


def _json(name: str) -> bytes:
    return (FIXTURES / name).read_bytes()


# Hugging Face ---------------------------------------------------------------------


def test_hf_cards_carry_licence_tag_and_sample_rows_follow() -> None:
    seen: list[httpx.Request] = []
    client = _routes(
        {
            "/api/datasets": (200, _json("hf_datasets_search_live.json")),
            "/splits": (200, _json("hf_splits_live.json")),
            "/first-rows": (200, _json("hf_first_rows_live.json")),
        },
        seen,
    )
    results = HuggingFaceProvider(client, limiter=_limiter()).search("squad dataset")
    cards = [r for r in results if r.origin.startswith("hf_dataset:")]
    rows = [r for r in results if r.origin.startswith("hf_row:")]
    assert cards and rows
    assert "Licence tag: cc-by-sa-4.0" in (cards[0].record_text or "")
    assert cards[0].source_type is SourceType.OFFICIAL_DOCUMENTATION
    assert len(rows) == 2
    assert rows[0].source_type is SourceType.OTHER
    assert "sample row 1" in (rows[0].record_text or "")


def test_hf_sample_failure_keeps_the_cards() -> None:
    client = _routes(
        {
            "/api/datasets": (200, _json("hf_datasets_search_live.json")),
            "/splits": (500, b"{}"),
        },
        [],
    )
    results = HuggingFaceProvider(client, limiter=_limiter()).search("squad dataset")
    assert results
    assert all(r.origin.startswith("hf_dataset:") for r in results)


def test_hf_token_is_sent_as_bearer_header_not_in_url() -> None:
    seen: list[httpx.Request] = []
    client = _routes({"/api/datasets": (200, b"[]")}, seen)
    HuggingFaceProvider(client, token="hf-test-token", limiter=_limiter()).search(
        "dataset"
    )
    assert seen[0].headers["Authorization"] == "Bearer hf-test-token"
    assert "hf-test-token" not in str(seen[0].url)


def test_hf_skipped_without_dataset_trigger() -> None:
    seen: list[httpx.Request] = []
    assert (
        HuggingFaceProvider(_routes({}, seen), limiter=_limiter()).search("weather")
        == []
    )
    assert seen == []


# Zenodo ---------------------------------------------------------------------------


def test_zenodo_record_shows_licence_creators_and_url() -> None:
    client = _routes({"/api/records": (200, _json("zenodo_records_live.json"))}, [])
    results = ZenodoProvider(client, limiter=_limiter()).search("climate dataset")
    assert len(results) == 2
    first = results[0]
    assert first.url.startswith("https://zenodo.org/records/")
    assert "Licence: cc-by-4.0" in (first.record_text or "")
    assert "<" not in (first.record_text or "")  # HTML stripped from the description
    assert first.published_on is not None


def test_zenodo_rejects_response_without_hits() -> None:
    client = _routes({"/api/records": (200, b'{"status": 500}')}, [])
    with pytest.raises(ProviderError, match="no hits list"):
        ZenodoProvider(client, limiter=_limiter()).search("dataset")


def test_zenodo_token_is_a_bearer_header() -> None:
    seen: list[httpx.Request] = []
    client = _routes({"/api/records": (200, b'{"hits": {"hits": []}}')}, seen)
    ZenodoProvider(client, token="zen-test-token", limiter=_limiter()).search("dataset")
    assert seen[0].headers["Authorization"] == "Bearer zen-test-token"
    assert "zen-test-token" not in str(seen[0].url)


# Kaggle ---------------------------------------------------------------------------

KAGGLE_DOCUMENTED = json.dumps(
    [
        {
            "ref": "owner/sample-quakes",
            "title": "Sample earthquakes",
            "subtitle": "Documented shape only",
            "ownerName": "owner",
            "licenseName": "CC0: Public Domain",
            "downloadCount": 10,
            "lastUpdated": "2026-06-01T00:00:00Z",
        }
    ]
).encode()


def test_kaggle_sends_basic_auth_and_records_licence() -> None:
    seen: list[httpx.Request] = []
    client = _routes({"/api/v1/datasets/list": (200, KAGGLE_DOCUMENTED)}, seen)
    results = KaggleProvider(
        client, username="tester", key=SECRET, limiter=_limiter()
    ).search("earthquake dataset")
    expected = base64.b64encode(f"tester:{SECRET}".encode()).decode()
    assert seen[0].headers["Authorization"] == f"Basic {expected}"
    assert SECRET not in str(seen[0].url)
    assert results[0].url == "https://www.kaggle.com/datasets/owner/sample-quakes"
    assert "Licence: CC0: Public Domain" in (results[0].record_text or "")


@pytest.mark.parametrize(("username", "key"), [("", SECRET), ("tester", " ")])
def test_kaggle_needs_both_username_and_key(username: str, key: str) -> None:
    with pytest.raises(ValueError, match="both a username and a key"):
        KaggleProvider(httpx.Client(), username=username, key=key)
