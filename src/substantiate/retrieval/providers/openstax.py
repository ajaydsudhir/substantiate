"""OpenStax: open textbook search by title (CMS page API). Keyless.

Terms (openstax.org terms and help pages, read 2026-12-31): licences differ by book. The
help centre says most textbooks are CC BY-NC-SA 4.0 (no commercial use); some books are
CC BY 4.0. Attribution is the notice on each book page. The CMS API used here is the
site's own page API; no public API terms were found, so its use is UNVERIFIED and may
change without notice. Records give the title and book page, and never the book text.

Search runs only when the query names a textbook or course word.
"""

import re
from typing import Any

import httpx

from substantiate.domain.enums import SourceType
from substantiate.retrieval.interfaces import SearchResult
from substantiate.retrieval.providers.base import IntervalLimiter, ProviderError
from substantiate.retrieval.providers.market import get_json

API = "https://openstax.org/apps/cms/api/v2/pages/"
INTERVAL_S = 1.0
MAX_RESULTS = 3
MAX_QUERY_CHARS = 200
_TRIGGER = re.compile(r"\b(openstax|textbook|textbooks|open textbook|course)\b", re.I)


class OpenStaxProvider:
    name = "openstax"

    def __init__(
        self, client: httpx.Client, *, limiter: IntervalLimiter | None = None
    ) -> None:
        self._client = client
        self._limiter = limiter or IntervalLimiter(INTERVAL_S)

    def search(self, query: str) -> list[SearchResult]:
        if not _TRIGGER.search(query):
            return []
        term = " ".join(_TRIGGER.sub(" ", query).split())[:MAX_QUERY_CHARS]
        if not term:
            return []
        body = get_json(
            self._client,
            self._limiter,
            API,
            {
                "type": "books.Book",
                "search": term,
                "fields": "title",
                "limit": MAX_RESULTS,
            },
            label="OpenStax",
        )
        found = (_book(item) for item in _items(body))
        return [result for result in found if result is not None][:MAX_RESULTS]


def _items(body: Any) -> list[dict[str, Any]]:
    if not isinstance(body, dict) or not isinstance(body.get("items"), list):
        raise ProviderError("OpenStax response has no items list")
    return [item for item in body["items"] if isinstance(item, dict)]


def _book(item: dict[str, Any]) -> SearchResult | None:
    title = item.get("title")
    meta = item.get("meta")
    if not isinstance(title, str) or not isinstance(meta, dict):
        return None
    url = meta.get("html_url")
    if not isinstance(url, str) or not url.startswith("https://openstax.org/"):
        return None
    text = (
        f"OpenStax textbook: {title}. Licence varies by book (CC BY 4.0 or "
        f"CC BY-NC-SA 4.0); check the book page for the notice. "
        f"Source: OpenStax, {url}."
    )
    return SearchResult(
        provider=OpenStaxProvider.name,
        title=title,
        url=url,
        origin=f"openstax:{meta.get('slug', title)}",
        source_type=SourceType.OFFICIAL_DOCUMENTATION,
        published_on=None,
        snippet=text[:500],
        record_text=text,
    )
