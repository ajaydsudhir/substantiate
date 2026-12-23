"""Scholarly worker: free scholarly search via the provider registry, then full text.

The registry gives the free providers (arXiv, Semantic Scholar, OpenAlex, Crossref,
and GitHub search when configured) their call caps and failure isolation. A
provider that fails becomes a gap; the others still answer. arXiv abstract pages
are fetched as PDFs, the full text that the parser reads.
"""

import re

from substantiate.agents.interfaces import Bounds
from substantiate.agents.search_ingest import (
    Ingest,
    Lookup,
    SearchIngestWorker,
    SearchReply,
)
from substantiate.retrieval.interfaces import SearchResult
from substantiate.retrieval.providers.registry import ProviderRegistry, RegistrySearch

_ARXIV_ABSTRACT = re.compile(
    r"^https?://arxiv\.org/abs/(\d{4}\.\d{4,5})(?:v\d+)?/?$", re.IGNORECASE
)


def full_text_url(result: SearchResult) -> str:
    """The PDF of an arXiv paper. Every other URL is fetched as it is."""
    match = _ARXIV_ABSTRACT.match(result.url.strip())
    return f"https://arxiv.org/pdf/{match.group(1)}" if match else result.url


def _reply(outcome: RegistrySearch) -> SearchReply:
    gaps = tuple(
        f"{failure.provider}: {failure.reason}" for failure in outcome.failures
    )
    return SearchReply(results=outcome.results, gaps=gaps)


def scholarly_worker(
    *,
    registry: ProviderRegistry,
    ingest: Ingest,
    bounds: Bounds,
    lookups: tuple[Lookup, ...] = (),
    max_results: int = 5,
) -> SearchIngestWorker:
    return SearchIngestWorker(
        name="scholarly",
        search=lambda query: _reply(registry.search(query)),
        url_for=full_text_url,
        ingest=ingest,
        bounds=bounds,
        lookups=lookups,
        max_results=max_results,
    )
