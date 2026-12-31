"""Interfaces for retrieval over the stored knowledge base and for search providers.

`Retriever` ranks stored evidence for a query. `Reranker` reorders candidates
with a model that reads the query and each candidate together. `SearchProvider`
searches outside the knowledge base (scholarly APIs, Tavily). It returns
metadata only: fetching and ingesting results is ingestion's job.

Scores are comparable only within one retriever. Use rank fusion to combine
retrievers, never raw scores.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from typing import Protocol
from uuid import UUID

from substantiate.domain.enums import SourceType
from substantiate.retrieval.filters import Filters


@dataclass(frozen=True)
class Hit:
    evidence_id: UUID
    content: str
    score: float  # higher ranks first


class Retriever(Protocol):
    name: str

    def retrieve(self, query: str, filters: Filters, k: int) -> list[Hit]: ...


class Reranker(Protocol):
    name: str

    def rerank(self, query: str, candidates: Sequence[Hit], k: int) -> list[Hit]: ...


@dataclass(frozen=True)
class SearchResult:
    provider: str
    title: str
    url: str
    # DOI, arXiv id or URL of the work. The input to `lineage_key`.
    origin: str
    source_type: SourceType
    published_on: date | None
    snippet: str
    # Open-access PDF of the work, when the provider knows one. Preferred to the
    # snippet (the abstract) as the text to read.
    full_text_url: str | None = None
    # A structured record (a data value with its period and unit). When set, it is
    # stored as the evidence itself and no page is fetched.
    record_text: str | None = None
    # Full text as JATS XML (PubMed Central, open access). Parsed into sections when
    # ingested; a result that cannot be parsed falls back to its abstract.
    full_text_xml: bytes | None = None


@dataclass(frozen=True)
class WebImage:
    """An image on a result's page. `url` is fetched; `page_url` is that page."""

    url: str
    description: str
    page_url: str


class SearchProvider(Protocol):
    name: str

    def search(self, query: str) -> list[SearchResult]: ...
