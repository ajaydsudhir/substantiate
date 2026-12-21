"""Crossref works: query search and DOI lookup (`/works`, `/works/{doi}`).

`mailto` is the contact address for the polite pool. It comes from configuration
and is never a default in this code. Without it the public pool applies (one
request a second). The lookup also returns the version links Crossref records
(preprint, version of), so the caller can make aliases for `lineage_key`.
"""

from dataclasses import dataclass
from datetime import date
from typing import Any
from urllib.parse import quote

import httpx

from substantiate.domain.enums import SourceType
from substantiate.retrieval.interfaces import SearchResult
from substantiate.retrieval.providers.base import (
    IntervalLimiter,
    ProviderError,
    canonical_origin,
)

CROSSREF_URL = "https://api.crossref.org/works"
PUBLIC_INTERVAL_S = 1.0
POLITE_INTERVAL_S = 1.0 / 3.0
_VERSION_RELATIONS = {"is-preprint-of", "has-preprint", "is-version-of", "has-version"}
_PEER_REVIEWED = {"journal-article", "proceedings-article"}


@dataclass(frozen=True)
class CrossrefRecord:
    result: SearchResult
    issued: date | None
    related_dois: tuple[str, ...]


class CrossrefProvider:
    name = "crossref"

    def __init__(
        self,
        client: httpx.Client,
        *,
        mailto: str | None = None,
        max_results: int = 5,
        limiter: IntervalLimiter | None = None,
    ) -> None:
        if max_results < 1:
            raise ValueError("max_results must be at least 1")
        self._client = client
        self._mailto = mailto
        self._max_results = max_results
        interval = POLITE_INTERVAL_S if mailto else PUBLIC_INTERVAL_S
        self._limiter = limiter or IntervalLimiter(interval)

    def _params(self, **extra: str | int) -> dict[str, str | int]:
        params: dict[str, str | int] = dict(extra)
        if self._mailto:
            params["mailto"] = self._mailto
        return params

    def search(self, query: str) -> list[SearchResult]:
        if not query.strip():
            raise ValueError("query must not be blank")
        self._limiter.wait()
        response = self._client.get(
            CROSSREF_URL,
            params=self._params(query=query, rows=self._max_results),
        )
        response.raise_for_status()
        items = _message(response.json()).get("items")
        if not isinstance(items, list):
            raise ProviderError("Crossref response has no items list")
        results: list[SearchResult] = []
        for item in items:
            # An item without a DOI or title cannot be cited; skip it.
            if isinstance(item, dict) and item.get("DOI") and _title(item):
                results.append(_record(item).result)
        return results

    def lookup_doi(self, doi: str) -> CrossrefRecord | None:
        """The work with this DOI, or None when Crossref does not have it."""
        if not doi.strip():
            raise ValueError("doi must not be blank")
        self._limiter.wait()
        response = self._client.get(
            f"{CROSSREF_URL}/{quote(doi.strip(), safe='/')}",
            params=self._params(),
        )
        if response.status_code == 404:
            return None
        response.raise_for_status()
        item = _message(response.json())
        if not item.get("DOI") or not _title(item):
            raise ProviderError("Crossref record lacks a DOI or title")
        return _record(item)


def _message(body: Any) -> dict[str, Any]:
    if not isinstance(body, dict) or not isinstance(body.get("message"), dict):
        raise ProviderError("Crossref response has no message object")
    return body["message"]


def _title(item: dict[str, Any]) -> str:
    titles = item.get("title")
    if isinstance(titles, list) and titles and isinstance(titles[0], str):
        return " ".join(titles[0].split())
    return ""


def _record(item: dict[str, Any]) -> CrossrefRecord:
    doi = str(item["DOI"])
    url = str(item.get("URL") or f"https://doi.org/{doi}")
    kind = item.get("type")
    if kind in _PEER_REVIEWED:
        source_type = SourceType.PEER_REVIEWED_PAPER
    elif kind == "posted-content":
        source_type = SourceType.PREPRINT
    else:
        source_type = SourceType.OTHER
    issued = _issued(item.get("issued"))
    result = SearchResult(
        provider="crossref",
        title=_title(item),
        url=url,
        origin=canonical_origin(doi),
        source_type=source_type,
        published_on=issued,
        snippet="",
    )
    return CrossrefRecord(
        result=result,
        issued=issued,
        related_dois=_related_dois(item.get("relation")),
    )


def _issued(value: object) -> date | None:
    """First date-part list as a date. Missing month or day counts as January or 1."""
    if not isinstance(value, dict):
        return None
    parts = value.get("date-parts")
    if not isinstance(parts, list) or not parts or not isinstance(parts[0], list):
        return None
    numbers = parts[0]
    if not numbers or not isinstance(numbers[0], int):
        return None
    year = numbers[0]
    month = numbers[1] if len(numbers) > 1 and isinstance(numbers[1], int) else 1
    day = numbers[2] if len(numbers) > 2 and isinstance(numbers[2], int) else 1
    try:
        return date(year, month, day)
    except ValueError:
        return None


def _related_dois(relation: object) -> tuple[str, ...]:
    if not isinstance(relation, dict):
        return ()
    found: list[str] = []
    for kind, entries in relation.items():
        if kind not in _VERSION_RELATIONS or not isinstance(entries, list):
            continue
        for entry in entries:
            if isinstance(entry, dict) and entry.get("id-type") == "doi":
                found.append(str(entry["id"]))
    return tuple(found)
