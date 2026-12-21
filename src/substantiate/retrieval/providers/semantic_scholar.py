"""Semantic Scholar paper search (`GET /graph/v1/paper/search`).

The key is optional. Without it the public pool is shared, so calls are spaced
to one per second. Citation counts are not requested or returned yet.

An arXiv paper often has the DOI 10.48550/arXiv.<id>. `canonical_origin` maps it
to the arXiv id, so the same paper from arXiv and from here has one origin.
"""

from datetime import date
from typing import Any

import httpx

from substantiate.domain.enums import SourceType
from substantiate.retrieval.interfaces import SearchResult
from substantiate.retrieval.providers.base import (
    IntervalLimiter,
    ProviderError,
    canonical_origin,
)

S2_URL = "https://api.semanticscholar.org/graph/v1/paper/search"
MIN_INTERVAL_S = 1.0
FIELDS = "title,url,abstract,year,publicationDate,externalIds,publicationTypes"
_PEER_REVIEWED = {"JournalArticle", "Conference"}


class SemanticScholarProvider:
    name = "semantic_scholar"

    def __init__(
        self,
        client: httpx.Client,
        *,
        api_key: str | None = None,
        max_results: int = 5,
        limiter: IntervalLimiter | None = None,
    ) -> None:
        if max_results < 1:
            raise ValueError("max_results must be at least 1")
        self._client = client
        self._api_key = api_key
        self._max_results = max_results
        self._limiter = limiter or IntervalLimiter(MIN_INTERVAL_S)

    def search(self, query: str) -> list[SearchResult]:
        if not query.strip():
            raise ValueError("query must not be blank")
        headers = {"x-api-key": self._api_key} if self._api_key else {}
        self._limiter.wait()
        response = self._client.get(
            S2_URL,
            params={"query": query, "fields": FIELDS, "limit": self._max_results},
            headers=headers,
        )
        response.raise_for_status()
        body = response.json()
        if not isinstance(body, dict) or not isinstance(body.get("data"), list):
            raise ProviderError("Semantic Scholar response has no data list")
        return [_result(item) for item in body["data"]]


def _result(item: dict[str, Any]) -> SearchResult:
    title = item.get("title")
    if not isinstance(title, str) or not title:
        raise ProviderError("Semantic Scholar paper has no title")
    external = item.get("externalIds") or {}
    url = (
        item.get("url")
        or f"https://www.semanticscholar.org/paper/{item.get('paperId')}"
    )
    return SearchResult(
        provider="semantic_scholar",
        title=" ".join(title.split()),
        url=url,
        origin=_origin(external, url),
        source_type=_source_type(external, item.get("publicationTypes") or []),
        published_on=_date(item.get("publicationDate")),
        snippet=str(item.get("abstract") or ""),
    )


def _origin(external: dict[str, Any], url: str) -> str:
    doi = external.get("DOI")
    if isinstance(doi, str) and doi:
        return canonical_origin(doi)
    arxiv_id = external.get("ArXiv")
    if isinstance(arxiv_id, str) and arxiv_id:
        return f"arxiv:{arxiv_id}"
    return url


def _source_type(external: dict[str, Any], types: list[str]) -> SourceType:
    if _PEER_REVIEWED.intersection(types):
        return SourceType.PEER_REVIEWED_PAPER
    if external.get("ArXiv"):
        return SourceType.PREPRINT
    return SourceType.OTHER


def _date(value: object) -> date | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None
