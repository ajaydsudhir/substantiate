import httpx
import pytest

from substantiate.domain.enums import SourceType
from substantiate.domain.independence import lineage_key
from substantiate.retrieval.providers.arxiv import ArxivProvider, parse_feed
from substantiate.retrieval.providers.base import IntervalLimiter, ProviderError

FEED = b"""<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom">
  <entry>
    <id>http://arxiv.org/abs/2301.00001v2</id>
    <published>2023-01-01T18:00:00Z</published>
    <title>Dense retrieval for
      scientific claims</title>
    <summary>  We study   retrieval.  </summary>
  </entry>
  <entry>
    <id>http://arxiv.org/abs/2401.12345v1</id>
    <published>2024-01-22T09:30:00Z</published>
    <title>Second paper</title>
    <summary>Another abstract.</summary>
  </entry>
</feed>
"""

ERROR_FEED = b"""<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom">
  <entry>
    <id>http://arxiv.org/api/errors#incorrect_id</id>
    <title>Error</title>
    <summary>incorrect id format for 'bad'</summary>
  </entry>
</feed>
"""


class FakeClock:
    def __init__(self) -> None:
        self.now = 0.0
        self.sleeps: list[float] = []

    def clock(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds


def test_parses_entries_into_search_results() -> None:
    first, second = parse_feed(FEED)

    assert first.provider == "arxiv"
    assert first.title == "Dense retrieval for scientific claims"
    assert first.url == "http://arxiv.org/abs/2301.00001v2"
    assert first.origin == "arxiv:2301.00001"
    assert first.source_type is SourceType.PREPRINT
    assert first.published_on is not None
    assert first.published_on.isoformat() == "2023-01-01"
    assert first.snippet == "We study retrieval."
    assert second.origin == "arxiv:2401.12345"


def test_one_paper_with_two_versions_has_one_lineage_key() -> None:
    v1 = parse_feed(FEED.replace(b"2301.00001v2", b"2301.00001v1"))[0]

    assert lineage_key(v1.origin) == lineage_key("https://arxiv.org/abs/2301.00001v2")


def test_error_entry_is_raised_as_provider_error() -> None:
    with pytest.raises(ProviderError, match="incorrect id format"):
        parse_feed(ERROR_FEED)


def test_malformed_xml_is_a_provider_error() -> None:
    with pytest.raises(ProviderError, match="not XML"):
        parse_feed(b"<feed>")


def test_search_sends_terms_and_waits_between_calls() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, content=FEED)

    fake = FakeClock()
    provider = ArxivProvider(
        httpx.Client(transport=httpx.MockTransport(handler)),
        limiter=IntervalLimiter(3.0, clock=fake.clock, sleep=fake.sleep),
    )

    provider.search("dense retrieval")
    provider.search("claims")

    assert seen[0].url.params["search_query"] == "all:dense AND all:retrieval"
    assert seen[0].url.params["max_results"] == "5"
    assert fake.sleeps == [pytest.approx(3.0)]


def test_http_error_propagates() -> None:
    provider = ArxivProvider(
        httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(503)))
    )

    with pytest.raises(httpx.HTTPStatusError):
        provider.search("anything")


def test_empty_query_is_rejected_before_any_request() -> None:
    provider = ArxivProvider(
        httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(500)))
    )

    with pytest.raises(ValueError, match="at least one word"):
        provider.search("   ")


def test_entries_carry_their_pdf_as_full_text() -> None:
    feed = (
        b'<feed xmlns="http://www.w3.org/2005/Atom">'
        b"<entry><id>http://arxiv.org/abs/2501.00001v2</id>"
        b"<title>A paper</title><summary>An abstract.</summary>"
        b"<published>2025-01-02T00:00:00Z</published></entry></feed>"
    )

    (result,) = parse_feed(feed)

    assert result.full_text_url == "https://arxiv.org/pdf/2501.00001"
