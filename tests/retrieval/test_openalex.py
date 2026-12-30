import httpx
import pytest

from substantiate.domain.enums import SourceType
from substantiate.domain.independence import lineage_key
from substantiate.retrieval.providers.base import (
    CreditCap,
    CreditCapExceeded,
    IntervalLimiter,
    ProviderError,
)
from substantiate.retrieval.providers.openalex import OpenAlexProvider

KEY = "oa-test-key-not-real"
BODY = {
    "meta": {"count": 2},
    "results": [
        {
            "id": "https://openalex.org/W1",
            "doi": "https://doi.org/10.1000/abc",
            "display_name": "Claim   verification",
            "publication_date": "2023-05-02",
            "type": "article",
            "primary_location": {"landing_page_url": "https://journal.example/abc"},
            "cited_by_count": 12,
        },
        {
            "id": "https://openalex.org/W2",
            "doi": None,
            "display_name": "Preprint",
            "publication_date": None,
            "type": "preprint",
            "primary_location": None,
            "cited_by_count": 0,
        },
    ],
}


def _provider(
    handler: httpx.MockTransport, cap: CreditCap, *, api_key: str | None = None
) -> OpenAlexProvider:
    return OpenAlexProvider(
        httpx.Client(transport=handler),
        cap=cap,
        api_key=api_key,
        limiter=IntervalLimiter(0.0),
    )


def _ok(remaining: str = "990") -> httpx.Response:
    return httpx.Response(200, json=BODY, headers={"X-RateLimit-Remaining": remaining})


def test_maps_works_to_search_results() -> None:
    provider = _provider(httpx.MockTransport(lambda r: _ok()), CreditCap(100))

    first, second = provider.search("claim verification")

    assert first.title == "Claim verification"
    assert first.url == "https://journal.example/abc"
    assert first.origin == "https://doi.org/10.1000/abc"
    assert first.source_type is SourceType.PEER_REVIEWED_PAPER
    assert first.published_on is not None
    assert first.published_on.isoformat() == "2023-05-02"
    assert second.source_type is SourceType.PREPRINT
    assert second.origin == "https://openalex.org/W2"
    assert second.url == "https://openalex.org/W2"


def test_doi_forms_share_a_lineage_key() -> None:
    provider = _provider(httpx.MockTransport(lambda r: _ok()), CreditCap(100))

    (first, _) = provider.search("q")

    assert lineage_key(first.origin) == lineage_key("10.1000/ABC")


def test_each_search_charges_ten_credits() -> None:
    cap = CreditCap(100)
    provider = _provider(httpx.MockTransport(lambda r: _ok()), cap)

    provider.search("q")

    assert cap.spent == 10


def test_key_is_sent_as_a_query_parameter() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return _ok()

    _provider(httpx.MockTransport(handler), CreditCap(100), api_key=KEY).search("q")

    assert seen[0].url.params["api_key"] == KEY
    assert seen[0].url.params["per_page"] == "5"


def test_daily_budget_from_the_header_stops_further_searches() -> None:
    sent: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        sent.append(request)
        return _ok(remaining="4")

    provider = _provider(httpx.MockTransport(handler), CreditCap(100))
    provider.search("first")  # answer reports 4 credits left

    with pytest.raises(ProviderError, match="daily budget is spent"):
        provider.search("second")
    assert len(sent) == 1


def test_error_message_never_contains_the_key() -> None:
    provider = _provider(
        httpx.MockTransport(lambda r: httpx.Response(500)),
        CreditCap(100),
        api_key=KEY,
    )

    with pytest.raises(ProviderError) as raised:
        provider.search("q")

    assert "HTTP 500" in str(raised.value)
    assert KEY not in str(raised.value)
    assert raised.value.__cause__ is None


def test_transport_failure_never_contains_the_key() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError(f"refused {request.url}")

    provider = _provider(httpx.MockTransport(handler), CreditCap(100), api_key=KEY)

    with pytest.raises(ProviderError) as raised:
        provider.search("q")

    assert KEY not in str(raised.value)


def test_cap_refuses_before_any_request() -> None:
    sent: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        sent.append(request)
        return _ok()

    provider = _provider(httpx.MockTransport(handler), CreditCap(5))

    with pytest.raises(CreditCapExceeded):
        provider.search("q")
    assert sent == []


def test_blank_query_and_bad_budget_header_are_rejected() -> None:
    provider = _provider(httpx.MockTransport(lambda r: _ok()), CreditCap(100))
    with pytest.raises(ValueError, match="must not be blank"):
        provider.search(" ")

    bad = _provider(
        httpx.MockTransport(lambda r: _ok(remaining="many")), CreditCap(100)
    )
    with pytest.raises(ProviderError, match="not a number"):
        bad.search("q")


def test_open_access_pdf_and_abstract_are_mapped() -> None:
    body = {
        "results": [
            {
                "id": "https://openalex.org/W9",
                "doi": None,
                "display_name": "Open work",
                "publication_date": "2024-01-02",
                "type": "article",
                "primary_location": {"landing_page_url": "https://j.example/w9"},
                "best_oa_location": {"pdf_url": "https://oa.example/w9.pdf"},
                "abstract_inverted_index": {"tool": [1], "A": [0], "works": [2]},
            },
            {
                "id": "https://openalex.org/W10",
                "display_name": "Closed work",
                "type": "article",
                "best_oa_location": None,
                "abstract_inverted_index": None,
            },
        ]
    }
    provider = _provider(
        httpx.MockTransport(lambda r: httpx.Response(200, json=body)),
        CreditCap(100),
    )

    open_work, closed_work = provider.search("tool")

    assert open_work.full_text_url == "https://oa.example/w9.pdf"
    assert open_work.snippet == "A tool works"
    assert closed_work.full_text_url is None
    assert closed_work.snippet == ""


def test_select_asks_only_for_root_level_fields() -> None:
    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.url.params["select"])
        return _ok()

    _provider(httpx.MockTransport(handler), CreditCap(100)).search("tool")

    assert "best_oa_location" in seen[0]
    assert "abstract_inverted_index" in seen[0]
    assert all("." not in field for field in seen[0].split(","))
