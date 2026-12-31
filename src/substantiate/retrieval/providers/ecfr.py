"""eCFR (National Archives): current Code of Federal Regulations sections. Keyless.

Terms (ecfr.gov developer resources; the developer page redirected in the checking
environment, so this is checked from secondary sources only, 2026-12-31): no key is
needed for the eCFR API. The Library of Congress says most of the CFR is public domain
as a US government work; reprinted material may keep its own copyright. The eCFR is
not an official legal edition: the Federal Register archives say so. The record says
so too. The section URL on ecfr.gov redirects in the checking environment, so the record
cites the CFR section by title and section number, not a page link.

The search runs on the API's full-text search over current sections. The excerpt keeps
the matched text with its emphasis tags removed.
"""

import re

import httpx

from substantiate.domain.enums import SourceType
from substantiate.retrieval.interfaces import SearchResult
from substantiate.retrieval.providers.base import IntervalLimiter, ProviderError
from substantiate.retrieval.providers.market import get_json

BASE = "https://www.ecfr.gov/api/search/v1/results"
PAGE = "https://www.ecfr.gov/"
INTERVAL_S = 1.0
MAX_RESULTS = 3
MAX_QUERY_CHARS = 200
MAX_EXCERPT_CHARS = 1000
_TAG = re.compile(r"<[^>]+>")
_SPACE = re.compile(r"\s+")


class EcfrProvider:
    name = "ecfr"

    def __init__(
        self, client: httpx.Client, *, limiter: IntervalLimiter | None = None
    ) -> None:
        self._client = client
        self._limiter = limiter or IntervalLimiter(INTERVAL_S)

    def search(self, query: str) -> list[SearchResult]:
        term = _SPACE.sub(" ", query).strip()[:MAX_QUERY_CHARS]
        if not term:
            raise ValueError("query must not be blank")
        body = get_json(
            self._client,
            self._limiter,
            BASE,
            {"query": term, "per_page": MAX_RESULTS},
            label="eCFR",
        )
        found = (_section_result(row) for row in _rows(body))
        return [result for result in found if result is not None][:MAX_RESULTS]


def _rows(body: object) -> list[dict[str, object]]:
    if not isinstance(body, dict):
        raise ProviderError("eCFR response is not a JSON object")
    rows = body.get("results")
    if not isinstance(rows, list):
        raise ProviderError("eCFR response has no results list")
    return [row for row in rows if isinstance(row, dict)]


def _section_result(row: dict[str, object]) -> SearchResult | None:
    hierarchy = row.get("hierarchy")
    headings = row.get("hierarchy_headings")
    if not isinstance(hierarchy, dict) or not isinstance(headings, dict):
        return None
    title = hierarchy.get("title")
    section = hierarchy.get("section")
    if not isinstance(title, str) or not isinstance(section, str):
        return None
    excerpt = _clean(row.get("full_text_excerpt"))[:MAX_EXCERPT_CHARS]
    cite = f"{title} CFR {section}"
    heading = (
        headings.get("section") if isinstance(headings.get("section"), str) else ""
    )
    text = (
        f"eCFR section {heading or section} ({cite}): {excerpt}. "
        "Source: eCFR, National Archives. The eCFR is not an official legal edition "
        "of the CFR."
    )
    return SearchResult(
        provider=EcfrProvider.name,
        title=cite,
        url=PAGE,
        origin=f"ecfr:{title}:{section}",
        source_type=SourceType.OFFICIAL_DOCUMENTATION,
        published_on=None,
        snippet=text[:500],
        record_text=text,
    )


def _clean(value: object) -> str:
    if not isinstance(value, str):
        return ""
    return _SPACE.sub(" ", _TAG.sub("", value)).strip()
