"""Wikidata entity search: labels and descriptions of items. Keyless.

Terms: Wikidata data is dedicated to the public domain under CC0 1.0 (the licence named
on Wikidata's own pages). That licence was NOT VERIFIED by reading the page here; the
owner confirms it. Each record cites the entity id and URL.

Domain-gated only (WEB route); no keyword trigger.
"""

from typing import Any

import httpx

from substantiate.domain.enums import SourceType
from substantiate.retrieval.interfaces import SearchResult
from substantiate.retrieval.providers.base import IntervalLimiter, ProviderError
from substantiate.retrieval.providers.market import get_json

API = "https://www.wikidata.org/w/api.php"
INTERVAL_S = 1.0
MAX_RESULTS = 3


class WikidataProvider:
    name = "wikidata"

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
                "action": "wbsearchentities",
                "search": query,
                "language": "en",
                "limit": MAX_RESULTS,
                "format": "json",
            },
            label="Wikidata",
        )
        hits = body.get("search") if isinstance(body, dict) else None
        if not isinstance(hits, list):
            raise ProviderError("Wikidata response has no search list")
        return [_entity(h) for h in hits if isinstance(h, dict) and "id" in h]


def _entity(hit: dict[str, Any]) -> SearchResult:
    item = str(hit["id"])
    label = str(hit.get("label") or item)
    description = str(hit.get("description") or "no description")
    url = f"https://www.wikidata.org/wiki/{item}"
    text = (
        f"Wikidata item {item}: {label}. {description}. "
        f"Source: {url}. Data licence CC0 (to be verified)."
    )
    return SearchResult(
        provider=WikidataProvider.name,
        title=f"Wikidata: {label} ({item})",
        url=url,
        origin=f"wikidata:{item}",
        source_type=SourceType.OTHER,
        published_on=None,
        snippet=text[:500],
        record_text=text,
    )
