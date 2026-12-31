"""PatentsView (USPTO): US patent search by title. Needs an API key.

Terms and limits (PatentsView FAQ and PatentSearch API reference, read 2026-12-31): data
are licensed CC BY 4.0, with attribution to PatentsView. Every request needs the header
X-Api-Key, and the limit is 45 requests per minute per key. Key issuance was reported as
possibly suspended, so the key may be unavailable. This connector waits 1.4 seconds
between requests. Records cite PatentsView and the USPTO patent number.

Search runs only when the query names a patent or invention word.
"""

import json
import re
from datetime import date
from typing import Any

import httpx

from substantiate.domain.enums import SourceType
from substantiate.retrieval.interfaces import SearchResult
from substantiate.retrieval.providers.base import IntervalLimiter, ProviderError
from substantiate.retrieval.providers.market import get_json

API = "https://search.patentsview.org/api/v1/patent/"
INTERVAL_S = 1.4  # 45 requests per minute
MAX_RESULTS = 3
MAX_QUERY_CHARS = 120
_TRIGGER = re.compile(
    r"\b(patent|patents|patented|invention|inventions)\b", re.IGNORECASE
)


class PatentsViewProvider:
    name = "patentsview"

    def __init__(
        self,
        client: httpx.Client,
        *,
        api_key: str,
        limiter: IntervalLimiter | None = None,
    ) -> None:
        if not api_key.strip():
            raise ValueError("PatentsView needs an API key")
        self._client = client
        self._key = api_key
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
                "q": json.dumps({"_text_any": {"patent_title": term}}),
                "f": json.dumps(["patent_id", "patent_title", "patent_date"]),
                "o": json.dumps({"size": MAX_RESULTS}),
            },
            label="PatentsView",
            headers={"X-Api-Key": self._key},
        )
        return _patents(body)


def _patents(body: Any) -> list[SearchResult]:
    if not isinstance(body, dict) or not isinstance(body.get("patents"), list):
        raise ProviderError("PatentsView response has no patents list")
    found: list[SearchResult] = []
    for patent in body["patents"][:MAX_RESULTS]:
        if not isinstance(patent, dict) or not isinstance(patent.get("patent_id"), str):
            continue
        found.append(_result(patent))
    return found


def _result(patent: dict[str, Any]) -> SearchResult:
    number = patent["patent_id"]
    title = (
        patent.get("patent_title")
        if isinstance(patent.get("patent_title"), str)
        else ""
    )
    granted = _day(patent.get("patent_date"))
    url = f"https://patents.google.com/patent/US{number}"
    text = (
        f"US patent {number} (granted "
        f"{granted.isoformat() if granted else 'not given'}): "
        f"{title or 'title not given'}. Source: PatentsView, licence CC BY 4.0, "
        f"attribute PatentsView. Link: {url}."
    )
    return SearchResult(
        provider=PatentsViewProvider.name,
        title=f"US patent {number}: {title}".strip(": "),
        url=url,
        origin=f"patentsview:{number}",
        source_type=SourceType.OFFICIAL_REPORT,
        published_on=granted,
        snippet=text[:500],
        record_text=text,
    )


def _day(value: Any) -> date | None:
    if not isinstance(value, str):
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None
