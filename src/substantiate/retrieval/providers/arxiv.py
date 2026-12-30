"""arXiv search through the Atom query API (`GET /api/query`).

arXiv asks for one request every 3 seconds from one connection (spike 38), so
calls go through an interval limiter. Keyword search: each word must appear in
the title, abstract or other fields (`all:`). Responses above MAX_BYTES are
refused before parsing.
"""

import re
import xml.etree.ElementTree as ET
from datetime import date

import httpx

from substantiate.domain.enums import SourceType
from substantiate.retrieval.interfaces import SearchResult
from substantiate.retrieval.providers.base import IntervalLimiter, ProviderError

ARXIV_URL = "https://export.arxiv.org/api/query"
MIN_INTERVAL_S = 3.0
MAX_BYTES = 2_000_000
_ATOM = "{http://www.w3.org/2005/Atom}"
_VERSION = re.compile(r"v\d+$")


class ArxivProvider:
    name = "arxiv"

    def __init__(
        self,
        client: httpx.Client,
        *,
        max_results: int = 5,
        limiter: IntervalLimiter | None = None,
    ) -> None:
        if max_results < 1:
            raise ValueError("max_results must be at least 1")
        self._client = client
        self._max_results = max_results
        self._limiter = limiter or IntervalLimiter(MIN_INTERVAL_S)

    def search(self, query: str) -> list[SearchResult]:
        words = query.split()
        if not words:
            raise ValueError("query must contain at least one word")
        search_query = " AND ".join(f"all:{word}" for word in words)
        self._limiter.wait()
        response = self._client.get(
            ARXIV_URL,
            params={
                "search_query": search_query,
                "start": 0,
                "max_results": self._max_results,
            },
        )
        response.raise_for_status()
        if len(response.content) > MAX_BYTES:
            raise ProviderError("arXiv response is larger than the size limit")
        return parse_feed(response.content)


def parse_feed(body: bytes) -> list[SearchResult]:
    try:
        root = ET.fromstring(body)
    except ET.ParseError as error:
        raise ProviderError(f"arXiv response is not XML: {error}") from error
    results: list[SearchResult] = []
    for entry in root.findall(f"{_ATOM}entry"):
        identifier = _text(entry, "id")
        if "api/errors" in identifier:
            # arXiv reports a bad query as an entry, not as an HTTP error.
            raise ProviderError(f"arXiv error: {_text(entry, 'summary')}")
        abs_url = identifier
        arxiv_id = _VERSION.sub("", abs_url.rsplit("/abs/", 1)[-1])
        results.append(
            SearchResult(
                provider="arxiv",
                title=_squash(_text(entry, "title")),
                url=abs_url,
                origin=f"arxiv:{arxiv_id}",
                source_type=SourceType.PREPRINT,
                published_on=_date(_text(entry, "published")),
                snippet=_squash(_text(entry, "summary")),
                full_text_url=f"https://arxiv.org/pdf/{arxiv_id}",
            )
        )
    return results


def _text(entry: ET.Element, tag: str) -> str:
    element = entry.find(f"{_ATOM}{tag}")
    if element is None or element.text is None:
        raise ProviderError(f"arXiv entry lacks {tag}")
    return element.text


def _squash(text: str) -> str:
    return " ".join(text.split())


def _date(stamp: str) -> date:
    # arXiv gives a UTC timestamp, for example 2023-01-31T18:00:00Z.
    return date.fromisoformat(stamp[:10])
