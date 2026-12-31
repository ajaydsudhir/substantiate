"""Zenodo research records: datasets, papers and software deposits. Keyless; token
optional.

Terms, read 2026-12-31 (Zenodo policy page): "Unless specified otherwise, Zenodo
metadata may be freely reused under the CC0 waiver." Each record keeps its own licence
and users must respect it. The record's licence id is shown in every record. Zenodo's
API rate limits and token rules were NOT VERIFIED by reading the API page here.

Search runs only when the query names a dataset, corpus or Zenodo.
"""

import re
from datetime import date
from typing import Any

import httpx

from substantiate.domain.enums import SourceType
from substantiate.retrieval.interfaces import SearchResult
from substantiate.retrieval.providers.base import IntervalLimiter, ProviderError
from substantiate.retrieval.providers.market import get_json
from substantiate.retrieval.providers.plain import strip_html

API = "https://zenodo.org/api/records"
INTERVAL_S = 1.0
MAX_RESULTS = 3
_TRIGGER = re.compile(r"\b(datasets?|corpus|corpora|zenodo)\b", re.IGNORECASE)


class ZenodoProvider:
    name = "zenodo"

    def __init__(
        self,
        client: httpx.Client,
        *,
        token: str | None = None,
        limiter: IntervalLimiter | None = None,
    ) -> None:
        self._client = client
        self._headers = {"Authorization": f"Bearer {token}"} if token else None
        self._limiter = limiter or IntervalLimiter(INTERVAL_S)

    def search(self, query: str) -> list[SearchResult]:
        if not _TRIGGER.search(query):
            return []
        body = get_json(
            self._client,
            self._limiter,
            API,
            {"q": query, "size": MAX_RESULTS},
            label="Zenodo",
            headers=self._headers,
        )
        hits = body.get("hits", {}).get("hits") if isinstance(body, dict) else None
        if not isinstance(hits, list):
            raise ProviderError("Zenodo response has no hits list")
        return [_record(h) for h in hits if isinstance(h, dict) and "metadata" in h]


def _record(hit: dict[str, Any]) -> SearchResult:
    meta = hit["metadata"] if isinstance(hit.get("metadata"), dict) else {}
    licence = (
        meta.get("license", {}).get("id")
        if isinstance(meta.get("license"), dict)
        else None
    )
    creators = [
        c["name"]
        for c in meta.get("creators", [])
        if isinstance(c, dict) and "name" in c
    ]
    title = str(meta.get("title") or hit.get("title") or "untitled")
    url = str(
        hit.get("links", {}).get("self_html")
        or f"https://zenodo.org/records/{hit.get('id', '')}"
    )
    description = strip_html(str(meta.get("description") or ""))[:300]
    text = (
        f"Zenodo record {hit.get('id', '?')}: {title}. "
        f"Creators: {', '.join(creators[:5]) or 'not stated'}. "
        f"Licence: {licence or 'not stated on the record'}. "
        f"Published {meta.get('publication_date', 'unknown date')}. "
        f"{description} Source: zenodo.org, record {hit.get('id', '?')}."
    )
    return SearchResult(
        provider=ZenodoProvider.name,
        title=title,
        url=url,
        origin=f"zenodo:{hit.get('id', '?')}",
        source_type=SourceType.OTHER,
        published_on=_day(str(meta.get("publication_date") or "")),
        snippet=text[:500],
        record_text=text,
    )


def _day(value: str) -> date | None:
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None
