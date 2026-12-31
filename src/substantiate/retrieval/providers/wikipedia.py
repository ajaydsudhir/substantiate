"""Wikipedia (English) full-text search: article snippets. Keyless.

Terms: article text is licensed CC BY-SA 4.0 (plus GFDL for older text), with
attribution required. Wikimedia's Terms of Use and API etiquette (a descriptive User-
Agent) were NOT VERIFIED by reading the pages here. The attribution wording and the
licence are shown in each record. Licence to be verified by the owner before public use.

Domain-gated only (WEB route); no keyword trigger, so it runs whenever its domain runs.
"""

from datetime import date
from typing import Any
from urllib.parse import quote

import httpx

from substantiate.domain.enums import SourceType
from substantiate.retrieval.interfaces import SearchResult
from substantiate.retrieval.providers.base import IntervalLimiter, ProviderError
from substantiate.retrieval.providers.market import get_json
from substantiate.retrieval.providers.plain import strip_html

API = "https://en.wikipedia.org/w/api.php"
INTERVAL_S = 1.0
MAX_RESULTS = 3


class WikipediaProvider:
    name = "wikipedia"

    def __init__(
        self, client: httpx.Client, *, limiter: IntervalLimiter | None = None
    ) -> None:
        self._client = client
        self._limiter = limiter or IntervalLimiter(INTERVAL_S)

    def search(self, query: str) -> list[SearchResult]:
        body = get_json(
            self._client,
            self._limiter,
            API,
            {
                "action": "query",
                "list": "search",
                "srsearch": query,
                "srlimit": MAX_RESULTS,
                "srprop": "snippet|timestamp",
                "format": "json",
            },
            label="Wikipedia",
        )
        hits = body.get("query", {}).get("search") if isinstance(body, dict) else None
        if not isinstance(hits, list):
            raise ProviderError("Wikipedia response has no search list")
        return [_article(h) for h in hits if isinstance(h, dict) and "title" in h]


def _article(hit: dict[str, Any]) -> SearchResult:
    title = str(hit["title"])
    url = f"https://en.wikipedia.org/wiki/{quote(title.replace(' ', '_'))}"
    snippet = strip_html(str(hit.get("snippet") or ""))[:500]
    text = (
        f"Wikipedia article '{title}': {snippet} "
        f"Source: en.wikipedia.org, last edited {hit.get('timestamp', 'unknown')}. "
        "Text licence CC BY-SA 4.0 (licence to be verified)."
    )
    return SearchResult(
        provider=WikipediaProvider.name,
        title=f"Wikipedia: {title}",
        url=url,
        origin=f"wikipedia:{hit.get('pageid', title)}",
        source_type=SourceType.WIKI_ARTICLE,
        published_on=_day(str(hit.get("timestamp") or "")),
        snippet=snippet,
        record_text=text,
    )


def _day(value: str) -> date | None:
    try:
        return date.fromisoformat(value[:10])
    except ValueError:
        return None
