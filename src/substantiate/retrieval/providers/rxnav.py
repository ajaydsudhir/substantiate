"""RxNav (NLM): RxNorm concepts for a drug named in a query. Keyless.

Terms (lhncbc.nlm.nih.gov/RxNav/TermsofService.html and the RxNorm terms, checked
2026-12-31 from search excerpts; a direct fetch of the page returned HTTP 403): no
licence is needed to use the RxNorm API; use is free of charge; the API allows
20 requests a second per IP, and above that NLM answers HTTP 403. Products should give
a credit statement, and the NLM name and logo may not be used to endorse a product.
The paced interval below stays at 10 a second. Full RxNorm downloads need a UMLS
licence; this connector uses the API only.

Two calls per concept: `rxcui.json` finds the RxNorm IDs (RXCUI) for a name, and
`properties.json` gives each ID's name and term type (for example IN for an ingredient).
The record cites each ID exactly, so a claim can point at a code.
"""

from typing import Any

import httpx

from substantiate.domain.enums import SourceType
from substantiate.retrieval.interfaces import SearchResult
from substantiate.retrieval.providers.base import IntervalLimiter, ProviderError
from substantiate.retrieval.providers.market import get_json
from substantiate.retrieval.providers.openfda import drug_names

BASE = "https://rxnav.nlm.nih.gov/REST"
PAGE = "https://rxnav.nlm.nih.gov/"
INTERVAL_S = 0.1
MAX_CONCEPTS = 3


class RxNavProvider:
    name = "rxnav"

    def __init__(
        self, client: httpx.Client, *, limiter: IntervalLimiter | None = None
    ) -> None:
        self._client = client
        self._limiter = limiter or IntervalLimiter(INTERVAL_S)

    def search(self, query: str) -> list[SearchResult]:
        if not query.strip():
            raise ValueError("query must not be blank")
        results: list[SearchResult] = []
        for name in drug_names(query):
            concepts = self._concepts(name)
            if concepts:
                results.append(_concepts_result(name, concepts))
        return results

    def _concepts(self, name: str) -> list[tuple[str, str, str]]:
        ids = get_json(
            self._client,
            self._limiter,
            f"{BASE}/rxcui.json",
            {"name": name, "search": 1},
            label="RxNav",
        )
        concepts: list[tuple[str, str, str]] = []
        for rxcui in _rxcuis(ids)[:MAX_CONCEPTS]:
            props = get_json(
                self._client,
                self._limiter,
                f"{BASE}/rxcui/{rxcui}/properties.json",
                {},
                label="RxNav",
            )
            concept = _properties(props)
            if concept is not None:
                concepts.append((rxcui, concept[0], concept[1]))
        return concepts


def _rxcuis(body: Any) -> list[str]:
    """The RXCUI strings in an rxcui.json response."""
    if not isinstance(body, dict):
        raise ProviderError("RxNav response is not a JSON object")
    group = body.get("idGroup")
    ids = group.get("rxnormId") if isinstance(group, dict) else None
    if not isinstance(ids, list):
        return []
    return [i for i in ids if isinstance(i, str) and i.isdigit()]


def _properties(body: Any) -> tuple[str, str] | None:
    """(name, term type) from a properties.json response, or None if absent."""
    if not isinstance(body, dict):
        raise ProviderError("RxNav response is not a JSON object")
    props = body.get("properties")
    if not isinstance(props, dict):
        return None
    label, term = props.get("name"), props.get("tty")
    if not isinstance(label, str) or not isinstance(term, str):
        return None
    return label, term


def _concepts_result(name: str, concepts: list[tuple[str, str, str]]) -> SearchResult:
    listed = "; ".join(
        f"{label} (RXCUI {rxcui}, term type {term})" for rxcui, label, term in concepts
    )
    text = (
        f"RxNorm concepts matching {name}: {listed}. "
        "Source: RxNorm, National Library of Medicine (RxNav)."
    )
    return SearchResult(
        provider=RxNavProvider.name,
        title=f"RxNorm concepts: {name}",
        url=PAGE,
        origin=f"rxnav:drug:{name}",
        source_type=SourceType.OFFICIAL_DOCUMENTATION,
        published_on=None,
        snippet=text,
        record_text=text,
    )
