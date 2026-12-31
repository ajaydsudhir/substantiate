"""GDELT DOC 2.0 API: news articles from the last 7 days. Keyless.

Terms, read 2026-12-31 (gdeltproject.org/about, blog): datasets may be used without fee,
rehosted and redistributed, and "any use or redistribution must include a citation to
the GDELT Project and a link to its website". The DOC API is not named on that page, so
its own terms were NOT VERIFIED. Records cite GDELT and link to the article.

Rate limit: the service answers HTTP 429 above one request per five seconds. The
interval is set to 5 s and a 429 surfaces as a ProviderError, never as a retry burst.

Search runs only when the query names news or headlines.
"""

import re
from datetime import date, datetime
from typing import Any

import httpx

from substantiate.domain.enums import SourceType
from substantiate.retrieval.interfaces import SearchResult
from substantiate.retrieval.providers.base import IntervalLimiter, ProviderError
from substantiate.retrieval.providers.market import get_json

API = "https://api.gdeltproject.org/api/v2/doc/doc"
INTERVAL_S = 5.0
MAX_RESULTS = 5
TIMESPAN = "7d"
_TRIGGER = re.compile(
    r"\b(news|headlines?|press coverage|media coverage)\b", re.IGNORECASE
)
_UNSAFE = re.compile(r'["()]')


class GdeltProvider:
    name = "gdelt"

    def __init__(
        self, client: httpx.Client, *, limiter: IntervalLimiter | None = None
    ) -> None:
        self._client = client
        self._limiter = limiter or IntervalLimiter(INTERVAL_S)

    def search(self, query: str) -> list[SearchResult]:
        if not _TRIGGER.search(query):
            return []
        body = get_json(
            self._client,
            self._limiter,
            API,
            {
                "query": _UNSAFE.sub(" ", query)[:200],
                "mode": "artlist",
                "format": "json",
                "maxrecords": MAX_RESULTS,
                "timespan": TIMESPAN,
            },
            label="GDELT",
        )
        if not isinstance(body, dict) or not isinstance(body.get("articles"), list):
            raise ProviderError("GDELT response has no articles list")
        return [
            _article(a) for a in body["articles"] if isinstance(a, dict) and "url" in a
        ]


def _article(item: dict[str, Any]) -> SearchResult:
    url = str(item["url"])
    title = str(item.get("title") or url)
    text = (
        f"News article: {title}. Outlet: {item.get('domain') or 'unknown'}. "
        f"Language: {item.get('language') or 'unknown'}. "
        f"Source country: {item.get('sourcecountry') or 'unknown'}. "
        f"Seen {item.get('seendate') or 'unknown'}. "
        "Source: GDELT Project (gdeltproject.org), linking to the article."
    )
    return SearchResult(
        provider=GdeltProvider.name,
        title=title,
        url=url,
        origin=url,
        source_type=SourceType.NEWS_ARTICLE,
        published_on=_seen(str(item.get("seendate") or "")),
        snippet=text[:500],
        record_text=text,
    )


def _seen(value: str) -> date | None:
    # GDELT timestamps look like 20261231T120000Z (UTC).
    try:
        return datetime.strptime(value, "%Y%m%dT%H%M%SZ").date()
    except ValueError:
        return None
