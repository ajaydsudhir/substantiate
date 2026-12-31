"""ERIC (US Education Resources Information Center): bibliographic records. Keyless.

Terms (eric.ed.gov/?copyright, read 2026-12-31): the site states no licence and no
attribution rule. Full-text works are protected by copyright held by authors or
publishers, and ERIC cannot grant reuse. Use beyond fair use needs the owner's
permission. Records here are bibliographic only (title, authors, year, ERIC ID and
link). No full text and no abstract are stored. The API page states no key or rate
limit; the API is called at 1 request per second as this project's own cap.

Search runs only when the query names an education word, so non-education questions
do not query ERIC.
"""

import re
from typing import Any

import httpx

from substantiate.domain.enums import SourceType
from substantiate.retrieval.interfaces import SearchResult
from substantiate.retrieval.providers.base import IntervalLimiter, ProviderError
from substantiate.retrieval.providers.market import get_json

API = "https://api.ies.ed.gov/eric/"
PAGE = "https://eric.ed.gov/?id="
INTERVAL_S = 1.0
MAX_RESULTS = 3
MAX_QUERY_CHARS = 200
_TRIGGER = re.compile(
    r"\b(education|educational|school|schools|student|students|teacher|teachers|"
    r"classroom|curriculum|learning|reading|literacy|college|university)\b",
    re.IGNORECASE,
)


class EricProvider:
    name = "eric"

    def __init__(
        self, client: httpx.Client, *, limiter: IntervalLimiter | None = None
    ) -> None:
        self._client = client
        self._limiter = limiter or IntervalLimiter(INTERVAL_S)

    def search(self, query: str) -> list[SearchResult]:
        if not _TRIGGER.search(query):
            return []
        term = " ".join(query.split())[:MAX_QUERY_CHARS]
        body = get_json(
            self._client,
            self._limiter,
            API,
            {
                "search": term,
                "format": "json",
                "rows": MAX_RESULTS,
                "fl": "id,title,author,publicationdateyear",
            },
            label="ERIC",
        )
        return [
            result
            for result in (_record(doc) for doc in _docs(body))
            if result is not None
        ][:MAX_RESULTS]


def _docs(body: Any) -> list[dict[str, Any]]:
    if not isinstance(body, dict) or not isinstance(body.get("response"), dict):
        raise ProviderError("ERIC response has no response object")
    docs = body["response"].get("docs")
    if not isinstance(docs, list):
        raise ProviderError("ERIC response has no docs list")
    return [doc for doc in docs if isinstance(doc, dict)]


def _record(doc: dict[str, Any]) -> SearchResult | None:
    eric_id = doc.get("id")
    title = doc.get("title")
    if not isinstance(eric_id, str) or not isinstance(title, str):
        return None
    authors = doc.get("author")
    names = (
        [a for a in authors if isinstance(a, str)] if isinstance(authors, list) else []
    )
    year = doc.get("publicationdateyear")
    year_text = (
        str(year) if isinstance(year, (int, str)) and str(year).strip() else "n.d."
    )
    url = f"{PAGE}{eric_id}"
    text = (
        f"ERIC {eric_id}: {title}. Authors: {', '.join(names) or 'not given'}. "
        f"Year: {year_text}. Bibliographic record only; full text is copyrighted "
        f"and not stored. Source: ERIC, {url}."
    )
    return SearchResult(
        provider=EricProvider.name,
        title=title,
        url=url,
        origin=f"eric:{eric_id}",
        source_type=SourceType.PEER_REVIEWED_PAPER,
        published_on=None,
        snippet=text[:500],
        record_text=text,
    )
