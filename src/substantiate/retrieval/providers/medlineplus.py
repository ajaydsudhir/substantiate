"""MedlinePlus (NLM): consumer health topics for the query. Keyless.

Terms (medlineplus.gov/connect/service.html and the MedlinePlus copyright page, checked
2026-12-31 from search excerpts): MedlinePlus Connect and the search web service are
free, with no registration or licence. Attribution is required: say the information is
from MedlinePlus.gov. Do not use the MedlinePlus logo or imply that MedlinePlus endorses
a product. Some images may not be reproduced or redistributed. This connector uses text
only. The terms text was not fetched in full: check it again before any public release.

Each record is one health topic: its title, its URL on medlineplus.gov, and a summary
truncated to MAX_SUMMARY_CHARS. The summary is HTML in the feed; tags are removed.
"""

import html
import re
import xml.etree.ElementTree as ET

import httpx

from substantiate.domain.enums import SourceType
from substantiate.retrieval.interfaces import SearchResult
from substantiate.retrieval.providers.base import (
    IntervalLimiter,
    ProviderError,
    fetch_bytes,
)

SEARCH_URL = "https://wsearch.nlm.nih.gov/ws/query"
INTERVAL_S = 0.5
MAX_TOPICS = 3
MAX_QUERY_CHARS = 200
MAX_SUMMARY_CHARS = 1500
_TAG = re.compile(r"<[^>]+>")
_SPACE = re.compile(r"\s+")


class MedlinePlusProvider:
    name = "medlineplus"

    def __init__(
        self, client: httpx.Client, *, limiter: IntervalLimiter | None = None
    ) -> None:
        self._client = client
        self._limiter = limiter or IntervalLimiter(INTERVAL_S)

    def search(self, query: str) -> list[SearchResult]:
        term = _SPACE.sub(" ", query).strip()[:MAX_QUERY_CHARS]
        if not term:
            raise ValueError("query must not be blank")
        body = fetch_bytes(
            self._client,
            self._limiter,
            SEARCH_URL,
            {"db": "healthTopics", "term": term, "retmax": MAX_TOPICS},
            label="MedlinePlus",
        )
        return [_topic_result(doc) for doc in _documents(body)]


def _documents(body: bytes) -> list[tuple[str, str, str]]:
    """(url, title, summary) for each topic in the search response."""
    try:
        root = ET.fromstring(body)
    except ET.ParseError:
        raise ProviderError("MedlinePlus response is not XML") from None
    topics: list[tuple[str, str, str]] = []
    for document in root.iter("document"):
        url = document.get("url") or ""
        fields = {
            (node.get("name") or ""): "".join(node.itertext())
            for node in document.findall("content")
        }
        title = _clean(fields.get("title", ""))
        summary = _clean(fields.get("FullSummary", ""))[:MAX_SUMMARY_CHARS]
        if url.startswith("https://medlineplus.gov/") and title:
            topics.append((url, title, summary))
    return topics[:MAX_TOPICS]


def _clean(text: str) -> str:
    """Plain text: HTML tags removed, entities decoded, spacing collapsed."""
    return _SPACE.sub(" ", html.unescape(_TAG.sub(" ", text))).strip()


def _topic_result(topic: tuple[str, str, str]) -> SearchResult:
    url, title, summary = topic
    text = (
        f"MedlinePlus health topic: {title}. {summary} "
        f"Source: MedlinePlus.gov (National Library of Medicine), {url}."
    )
    return SearchResult(
        provider=MedlinePlusProvider.name,
        title=f"MedlinePlus: {title}",
        url=url,
        origin=url,
        source_type=SourceType.OFFICIAL_DOCUMENTATION,
        published_on=None,
        snippet=text[:500],
        record_text=text,
    )
