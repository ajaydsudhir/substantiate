"""openFDA: drug labels and adverse-event reports (FAERS) for a drug named in a query.

Keyless. An openFDA key is optional and only raises the limit (sent as `api_key`). With
no key openFDA allows 240 requests a minute per IP; this connector paces to 4 a second.

Terms (open.fda.gov/terms, checked 2026-12-31): general openFDA data is CC0, with
attribution optional. Some data is not public domain (GMDN device content, which this
connector does not use). A drug name is taken from the query: each word of four or
more letters is looked up as a generic name, at most `MAX_NAMES` words.

Adverse-event records are spontaneous reports. They show that a reaction was reported
with a drug, not that the drug caused it, and not how often it occurs. The record says
so.
"""

import re
from typing import Any

import httpx

from substantiate.domain.enums import SourceType
from substantiate.retrieval.interfaces import SearchResult
from substantiate.retrieval.providers.base import IntervalLimiter, ProviderError
from substantiate.retrieval.providers.market import normalise_key

BASE = "https://api.fda.gov"
PAGE = "https://open.fda.gov/apis/"
INTERVAL_S = 0.25
MAX_NAMES = 2
TOP_REACTIONS = 5
MAX_LABEL_CHARS = 4000
_WORD = re.compile(r"[A-Za-z][A-Za-z-]{3,}")
_STOP = frozenset(
    {
        "what",
        "which",
        "when",
        "where",
        "does",
        "side",
        "effects",
        "effect",
        "drug",
        "drugs",
        "medicine",
        "treatment",
        "patients",
        "patient",
        "adverse",
        "events",
        "reports",
        "label",
        "labels",
        "about",
        "with",
        "from",
        "that",
        "this",
        "have",
        "were",
        "been",
        "they",
        "their",
        "there",
        "much",
        "many",
        "more",
        "most",
        "dose",
    }
)


def drug_names(query: str) -> list[str]:
    """Candidate drug names: the query words, minus common words, at most MAX_NAMES."""
    names: list[str] = []
    for word in _WORD.findall(query):
        lowered = word.lower()
        if lowered not in _STOP and lowered not in names:
            names.append(lowered)
    return names[:MAX_NAMES]


class OpenFdaProvider:
    name = "openfda"

    def __init__(
        self,
        client: httpx.Client,
        *,
        api_key: str | None = None,
        limiter: IntervalLimiter | None = None,
    ) -> None:
        self._client = client
        self._key = normalise_key(api_key)
        self._limiter = limiter or IntervalLimiter(INTERVAL_S)

    def search(self, query: str) -> list[SearchResult]:
        if not query.strip():
            raise ValueError("query must not be blank")
        results: list[SearchResult] = []
        for name in drug_names(query):
            labels = self._rows(
                "/drug/label.json", search=f'openfda.generic_name:"{name}"', limit=1
            )
            if not labels:
                continue
            results.append(_label_result(name, labels[0]))
            results.append(self._events_result(name))
        return results

    def _events_result(self, name: str) -> SearchResult:
        event = f'patient.drug.openfda.generic_name:"{name}"'
        total = self._total("/drug/event.json", search=event, limit=1)
        top = self._rows(
            "/drug/event.json",
            search=event,
            count="patient.reaction.reactionmeddrapt.exact",
            limit=TOP_REACTIONS,
        )
        return _events_record(name, total, top)

    def _get(self, path: str, params: dict[str, Any]) -> dict[str, Any] | None:
        """The JSON body, or None for no match (openFDA answers 404 then)."""
        self._limiter.wait()
        query = dict(params)
        if self._key is not None:
            query["api_key"] = self._key
        try:
            response = self._client.get(BASE + path, params=query)
        except httpx.HTTPError as error:
            # Name the failure only: the message would carry the key-bearing URL.
            raise ProviderError(
                f"openFDA request failed: {type(error).__name__}"
            ) from None
        if response.status_code == 404:
            return None
        if response.status_code >= 400:
            raise ProviderError(f"openFDA returned HTTP {response.status_code}")
        try:
            body = response.json()
        except ValueError:
            raise ProviderError("openFDA response is not JSON") from None
        if not isinstance(body, dict):
            raise ProviderError("openFDA response is not a JSON object")
        return body

    def _rows(self, path: str, **params: Any) -> list[dict[str, Any]]:
        body = self._get(path, params)
        if body is None:
            return []
        rows = body.get("results")
        if not isinstance(rows, list):
            raise ProviderError("openFDA response has no results list")
        return [row for row in rows if isinstance(row, dict)]

    def _total(self, path: str, **params: Any) -> int | None:
        body = self._get(path, params)
        if body is None:
            return 0
        meta = body.get("meta")
        results = meta.get("results") if isinstance(meta, dict) else None
        total = results.get("total") if isinstance(results, dict) else None
        return total if isinstance(total, int) else None


def _first(values: Any) -> str:
    if isinstance(values, list) and values and isinstance(values[0], str):
        return values[0]
    return ""


def _label_result(name: str, label: dict[str, Any]) -> SearchResult:
    openfda = label.get("openfda")
    openfda = openfda if isinstance(openfda, dict) else {}
    brand = _first(openfda.get("brand_name")) or name
    generic = _first(openfda.get("generic_name")) or name
    effective = str(label.get("effective_time") or "")
    indications = _first(label.get("indications_and_usage"))[:MAX_LABEL_CHARS]
    text = (
        f"FDA drug label for {brand} ({generic}), effective {effective}. "
        f"Indications and usage: {indications}. Source: openFDA drug label."
    )
    return SearchResult(
        provider=OpenFdaProvider.name,
        title=f"FDA drug label: {brand}",
        url=PAGE,
        origin=f"openfda:label:{generic.lower()}",
        source_type=SourceType.OFFICIAL_DOCUMENTATION,
        published_on=None,
        snippet=text,
        record_text=text,
    )


def _events_record(
    name: str, total: int | None, top: list[dict[str, Any]]
) -> SearchResult:
    reactions = [
        f"{row.get('term')} ({row.get('count')})"
        for row in top
        if row.get("term") is not None
    ]
    shown = "; ".join(reactions) if reactions else "none reported"
    count = "unknown" if total is None else str(total)
    text = (
        f"FDA adverse event reports for {name} in openFDA (FAERS): {count} reports. "
        f"Most frequent reported reactions: {shown}. These are spontaneous reports: "
        "they show a reaction reported with the drug, not that the drug caused it, "
        "and not how often it occurs."
    )
    return SearchResult(
        provider=OpenFdaProvider.name,
        title=f"FDA adverse event reports: {name}",
        url=PAGE,
        origin=f"openfda:events:{name}",
        source_type=SourceType.OFFICIAL_REPORT,
        published_on=None,
        snippet=text,
        record_text=text,
    )
