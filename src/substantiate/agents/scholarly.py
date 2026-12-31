"""Scholarly worker: free scholarly search via the provider registry, then full text.

The registry gives the free providers (arXiv, Semantic Scholar, OpenAlex, Crossref,
and GitHub search when configured) their call caps and failure isolation. A
provider that fails becomes a gap; the others still answer.

A result's text, in order of preference: its open-access full text (a PDF), then
its abstract, stored as `abstract_only` evidence. An abstract is used only when no
full text exists or it cannot be read. Results without a full text and without an
abstract fall back to their own page, as before.
"""

from uuid import uuid4

from sqlalchemy import Engine
from sqlalchemy.orm import Session

from substantiate.agents.interfaces import Bounds
from substantiate.agents.search_ingest import (
    Ingest,
    IngestError,
    IngestOutcome,
    Lookup,
    SearchIngestWorker,
    SearchReply,
)
from substantiate.agents.web_ingest import evidence_ids_of
from substantiate.domain.budget import Budget
from substantiate.domain.enums import Modality, SourceType
from substantiate.domain.evidence import Source
from substantiate.ingestion.elements import Element
from substantiate.ingestion.embedding import Embedder
from substantiate.ingestion.fetcher import FetchError
from substantiate.ingestion.jats import parse_jats
from substantiate.ingestion.parsers.base import ParseError
from substantiate.ingestion.pipeline import ingest_elements
from substantiate.retrieval.interfaces import SearchResult
from substantiate.retrieval.providers.registry import ProviderRegistry, RegistrySearch

ABSTRACT_METHOD = "abstract_only"
RECORD_METHOD = "structured_record"
JATS_METHOD = "jats_full_text"
# Only papers have abstracts to read. A repository description is not one.
_PAPER_TYPES = frozenset({SourceType.PREPRINT, SourceType.PEER_REVIEWED_PAPER})


def full_text_url(result: SearchResult) -> str:
    """The URL to read: the open-access PDF when known, else the result's own page."""
    return result.full_text_url or result.url


def scholarly_ingest(
    web: Ingest, abstracts: Ingest, jats: Ingest | None = None
) -> Ingest:
    """Read the full text first (JATS when given, else its open-access PDF or page);
    fall back to the abstract; else the own page."""

    def ingest(result: SearchResult, url: str, budget: Budget) -> IngestOutcome:
        if result.record_text is not None:
            return abstracts(result, url, budget)
        if result.full_text_xml is not None and jats is not None:
            try:
                return jats(result, url, budget)
            except IngestError:
                pass
        if result.full_text_url is None and _has_abstract(result):
            return abstracts(result, url, budget)
        try:
            return web(result, url, budget)
        except IngestError, FetchError:
            if _has_abstract(result):
                return abstracts(result, url, budget)
            raise

    return ingest


def make_abstract_ingest(engine: Engine, embedder: Embedder) -> Ingest:
    """Store one text-only result as one evidence row. No model call.

    A paper's abstract becomes `abstract_only` evidence. A structured record (a data
    value with its period and unit) becomes `structured_record` evidence.
    """

    def ingest(result: SearchResult, _url: str, budget: Budget) -> IngestOutcome:
        if result.record_text is not None:
            text = result.record_text
            method = RECORD_METHOD
            modality = Modality.STRUCTURED_RECORD
        elif _has_abstract(result):
            text = result.snippet
            method = ABSTRACT_METHOD
            modality = Modality.TEXT
        else:
            raise IngestError("no abstract")
        source = Source(
            id=uuid4(),
            source_type=result.source_type,
            origin=result.origin,
            published_on=result.published_on,
        )
        element = Element(text=text, modality=modality)
        with Session(engine) as db:
            report = ingest_elements(
                db,
                source=source,
                elements=[element],
                extraction_method=method,
                embedder=embedder,
            )
            ids = evidence_ids_of(db, report.source_id)
            db.commit()
        return IngestOutcome(evidence_ids=ids, budget=budget)

    return ingest


def make_jats_ingest(engine: Engine, embedder: Embedder) -> Ingest:
    """Store a JATS full text as one evidence row per body paragraph, each with its
    section path. No model call. A text that cannot be parsed is an IngestError."""

    def ingest(result: SearchResult, _url: str, budget: Budget) -> IngestOutcome:
        if result.full_text_xml is None:
            raise IngestError("no JATS full text")
        try:
            elements = parse_jats(result.full_text_xml)
        except ParseError as error:
            raise IngestError(str(error)) from None
        source = Source(
            id=uuid4(),
            source_type=result.source_type,
            origin=result.origin,
            published_on=result.published_on,
        )
        with Session(engine) as db:
            report = ingest_elements(
                db,
                source=source,
                elements=elements,
                extraction_method=JATS_METHOD,
                embedder=embedder,
            )
            ids = evidence_ids_of(db, report.source_id)
            db.commit()
        return IngestOutcome(evidence_ids=ids, budget=budget)

    return ingest


def _has_abstract(result: SearchResult) -> bool:
    return bool(result.snippet.strip()) and result.source_type in _PAPER_TYPES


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
