from datetime import date

import httpx
import pytest

from substantiate.domain.enums import SourceType
from substantiate.retrieval.providers.base import IntervalLimiter
from substantiate.retrieval.providers.sec_edgar import SecEdgarProvider

UA = "Example Research research@example.org"
TICKERS = {
    "0": {"cik_str": 320193, "ticker": "AAPL", "title": "Apple Inc."},
    "1": {"cik_str": 789019, "ticker": "MSFT", "title": "MICROSOFT CORP"},
}
SUBMISSIONS = {
    "filings": {
        "recent": {
            "accessionNumber": ["0000320193-24-000123", "0000320193-24-000100"],
            "form": ["10-K", "10-Q"],
            "filingDate": ["2024-11-01", "2024-08-02"],
            "primaryDocument": ["aapl-20240928.htm", "aapl-20240629.htm"],
        }
    }
}
FACTS = {
    "facts": {
        "us-gaap": {
            "Revenues": {
                "units": {
                    "USD": [
                        {
                            "val": 391035000000,
                            "end": "2024-09-28",
                            "filed": "2024-11-01",
                            "form": "10-K",
                            "accn": "0000320193-24-000123",
                        },
                        {
                            "val": 94930000000,
                            "end": "2024-06-29",
                            "filed": "2024-08-02",
                            "form": "10-Q",
                            "accn": "0000320193-24-000100",
                        },
                        {"val": "bad", "end": "2024-06-29", "accn": "x"},
                    ]
                }
            }
        }
    }
}


def _provider(seen: list[httpx.Request]) -> SecEdgarProvider:
    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if request.url.path == "/files/company_tickers.json":
            return httpx.Response(200, json=TICKERS)
        if request.url.path == "/submissions/CIK0000320193.json":
            return httpx.Response(200, json=SUBMISSIONS)
        if request.url.path == "/api/xbrl/companyfacts/CIK0000320193.json":
            return httpx.Response(200, json=FACTS)
        return httpx.Response(404)

    client = httpx.Client(transport=httpx.MockTransport(handler))
    return SecEdgarProvider(client, user_agent=UA, limiter=IntervalLimiter(0.0))


def test_user_agent_is_required() -> None:
    client = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(404)))
    with pytest.raises(ValueError, match="User-Agent"):
        SecEdgarProvider(client, user_agent="  ")


def test_declared_user_agent_is_sent_on_every_request() -> None:
    seen: list[httpx.Request] = []
    _provider(seen).search("AAPL")

    assert seen
    assert all(request.headers["User-Agent"] == UA for request in seen)


def test_search_by_ticker_returns_filings_with_archive_urls() -> None:
    results = _provider([]).search("AAPL")

    assert [r.title for r in results] == [
        "Apple Inc. 10-K filed 2024-11-01",
        "Apple Inc. 10-Q filed 2024-08-02",
    ]
    first = results[0]
    assert first.url == (
        "https://www.sec.gov/Archives/edgar/data/320193/"
        "000032019324000123/aapl-20240928.htm"
    )
    assert first.origin == "sec:0000320193:0000320193-24-000123"
    assert first.source_type is SourceType.OFFICIAL_REPORT
    assert first.published_on == date(2024, 11, 1)


def test_trailing_form_narrows_results() -> None:
    results = _provider([]).search("apple 10-Q")

    assert [r.title for r in results] == ["Apple Inc. 10-Q filed 2024-08-02"]


def test_unknown_company_returns_no_results() -> None:
    assert _provider([]).search("NO SUCH COMPANY") == []


def test_facts_carry_filing_index_url_and_skip_malformed_entries() -> None:
    facts = _provider([]).facts("AAPL", ["Revenues"])

    assert [fact.value for fact in facts] == [391035000000.0, 94930000000.0]
    newest = facts[0]
    assert newest.period_end == date(2024, 9, 28)
    assert newest.url == (
        "https://www.sec.gov/Archives/edgar/data/320193/"
        "000032019324000123/0000320193-24-000123-index.htm"
    )


def test_a_question_sentence_finds_the_company_by_name_and_form() -> None:
    results = _provider([]).search("What was Apple revenue in 2024? 10-K")

    assert [r.title for r in results] == [
        "Apple Inc. 10-K filed 2024-11-01",
    ]


def test_a_question_sentence_finds_the_company_by_ticker() -> None:
    results = _provider([]).search("AAPL outlook")

    assert len(results) == 2


def test_a_sentence_with_no_company_returns_no_results() -> None:
    assert _provider([]).search("how do interest rates affect housing") == []
