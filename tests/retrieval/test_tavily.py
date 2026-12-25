import json
from collections.abc import Callable
from pathlib import Path

import httpx
import pytest

from substantiate.domain.enums import SourceType
from substantiate.http_replay import RecordReplayTransport
from substantiate.retrieval.providers.base import (
    CreditCap,
    CreditCapExceeded,
    ProviderError,
)
from substantiate.retrieval.providers.tavily import TavilyProvider

KEY = "tvly-test-key-not-real"
BODY = {
    "query": "revenue growth",
    "results": [
        {
            "title": "Annual report",
            "url": "https://example.org/report",
            "content": "Revenue grew twelve percent.",
            "score": 0.91,
        }
    ],
}


def _client(
    handler: Callable[[httpx.Request], httpx.Response],
) -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(handler))


def _provider(
    client: httpx.Client,
    cap: CreditCap,
    *,
    search_depth: str = "basic",
    max_results: int = 5,
) -> TavilyProvider:
    return TavilyProvider(
        client,
        api_key=KEY,
        cap=cap,
        search_depth=search_depth,
        max_results=max_results,
    )


def test_parses_results_and_sends_key_only_in_the_header() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json=BODY)

    results = _provider(_client(handler), CreditCap(10)).search("revenue growth")

    assert len(results) == 1
    result = results[0]
    assert result.provider == "tavily"
    assert result.url == "https://example.org/report"
    assert result.origin == "https://example.org/report"
    assert result.source_type is SourceType.OTHER
    assert result.published_on is None
    assert result.snippet == "Revenue grew twelve percent."
    request = seen[0]
    assert request.url == "https://api.tavily.com/search"
    assert request.headers["authorization"] == f"Bearer {KEY}"
    assert KEY.encode() not in request.content


def test_each_call_charges_its_credit_price() -> None:
    cap = CreditCap(10)
    provider = _provider(
        _client(lambda request: httpx.Response(200, json=BODY)),
        cap,
        search_depth="advanced",
    )

    provider.search("q")

    assert cap.spent == 2


def test_refuses_a_call_over_the_cap_without_sending_it() -> None:
    sent: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        sent.append(request)
        return httpx.Response(200, json=BODY)

    provider = _provider(_client(handler), CreditCap(1), search_depth="advanced")

    with pytest.raises(CreditCapExceeded):
        provider.search("q")
    assert sent == []


def test_http_error_raises_and_the_call_stays_charged() -> None:
    cap = CreditCap(10)
    provider = _provider(
        _client(lambda request: httpx.Response(429, json={"detail": "limit"})), cap
    )

    with pytest.raises(httpx.HTTPStatusError):
        provider.search("q")
    assert cap.spent == 1


def test_body_without_results_is_a_provider_error() -> None:
    provider = _provider(
        _client(lambda request: httpx.Response(200, json={"oops": True})), CreditCap(10)
    )

    with pytest.raises(ProviderError, match="no results list"):
        provider.search("q")


def test_result_missing_a_url_is_a_provider_error() -> None:
    bad = {"results": [{"title": "no link", "content": "x"}]}
    provider = _provider(
        _client(lambda request: httpx.Response(200, json=bad)), CreditCap(10)
    )

    with pytest.raises(ProviderError, match="lacks field"):
        provider.search("q")


def test_unknown_search_depth_and_zero_results_are_rejected() -> None:
    client = _client(lambda request: httpx.Response(200, json=BODY))
    with pytest.raises(ValueError, match="search_depth"):
        _provider(client, CreditCap(1), search_depth="ultra")
    with pytest.raises(ValueError, match="max_results"):
        _provider(client, CreditCap(1), max_results=0)


def test_replay_answers_the_second_identical_search_without_network(
    tmp_path: Path,
) -> None:
    calls = {"network": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["network"] += 1
        return httpx.Response(200, json=BODY)

    transport = RecordReplayTransport(
        inner=httpx.MockTransport(handler), directory=tmp_path / "tavily"
    )
    first = _provider(httpx.Client(transport=transport), CreditCap(10)).search("q")
    second = _provider(httpx.Client(transport=transport), CreditCap(10)).search("q")

    assert calls["network"] == 1
    assert first == second


def test_replay_cache_on_disk_never_holds_the_api_key(tmp_path: Path) -> None:
    transport = RecordReplayTransport(
        inner=httpx.MockTransport(lambda request: httpx.Response(200, json=BODY)),
        directory=tmp_path / "tavily",
    )
    _provider(httpx.Client(transport=transport), CreditCap(10)).search("q")

    stored = [
        path.read_text(encoding="utf-8") for path in (tmp_path / "tavily").iterdir()
    ]
    assert stored
    assert all(KEY not in text for text in stored)
    assert json.loads(stored[0])["status_code"] == 200


IMAGES_BODY = {
    "query": "tool x context window",
    "results": [
        {
            "title": "Docs",
            "url": "https://example.org/docs",
            "content": "Context window is 8k tokens.",
            "images": [
                {"url": "https://example.org/fig1.png", "description": "Limits table"},
                {"url": "https://example.org/fig2.png"},
                {"description": "no url, skipped"},
            ],
        },
        {"title": "Blog", "url": "https://example.org/blog", "content": "x"},
    ],
}


def test_search_images_sends_include_images_and_keeps_each_image_page() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json=IMAGES_BODY)

    images = _provider(_client(handler), CreditCap(10)).search_images("q")

    assert [(i.url, i.description, i.page_url) for i in images] == [
        ("https://example.org/fig1.png", "Limits table", "https://example.org/docs"),
        ("https://example.org/fig2.png", "", "https://example.org/docs"),
    ]
    assert json.loads(seen[0].content)["include_images"] is True


def test_plain_search_does_not_ask_for_images() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json=BODY)

    _provider(_client(handler), CreditCap(10)).search("q")

    assert "include_images" not in json.loads(seen[0].content)


def test_search_images_charges_the_same_credit_as_search() -> None:
    cap = CreditCap(10)
    provider = _provider(
        _client(lambda request: httpx.Response(200, json=IMAGES_BODY)), cap
    )

    provider.search_images("q")

    assert cap.spent == 1
