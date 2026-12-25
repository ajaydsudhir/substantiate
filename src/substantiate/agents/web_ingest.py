"""Ingest for the search workers: fetch one page, parse it, store it as evidence.

Only HTML pages are ingested here. A PDF or any other type raises IngestError, which
the worker records as a gap, so the answer says what could not be read.
"""

from collections.abc import Sequence
from typing import Protocol
from uuid import UUID, uuid4

from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from substantiate.agents.search_ingest import Ingest, IngestError, IngestOutcome
from substantiate.domain.budget import Budget, Usage
from substantiate.domain.evidence import Source
from substantiate.ingestion.embedding import Embedder
from substantiate.ingestion.fetcher import FetchError, FetchResult
from substantiate.ingestion.html_parser import parse_html
from substantiate.ingestion.pipeline import ingest_elements
from substantiate.llm.types import LLMClient
from substantiate.retrieval.interfaces import SearchResult
from substantiate.storage.orm import EvidenceRow, SourceRow
from substantiate.verification.credibility import assess_source

HTML_TYPES = ("text/html", "application/xhtml+xml")
EXTRACTION_METHOD = "html"


class PageFetcher(Protocol):
    """What the adapter needs from a fetcher. ingestion.fetcher.Fetcher fits this."""

    def fetch(self, url: str) -> FetchResult: ...


def make_web_ingest(
    *,
    engine: Engine,
    fetcher: PageFetcher,
    embedder: Embedder,
    llm: LLMClient | None = None,
) -> Ingest:
    """`llm` writes the rationale of a new unrated source. Without it (seeding, which
    makes no paid calls) the rule's rationale is kept."""

    def ingest(result: SearchResult, url: str, budget: Budget) -> IngestOutcome:
        charged = budget.reserve(Usage(calls=1))
        try:
            page = fetcher.fetch(url)
        except FetchError as error:
            raise IngestError(f"fetch failed: {type(error).__name__}") from error
        if not page.content_type.lower().startswith(HTML_TYPES):
            raise IngestError("page is not HTML")
        elements = parse_html(page.body)
        if not elements:
            raise IngestError("page has no text")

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
                extraction_method=EXTRACTION_METHOD,
                embedder=embedder,
            )
            ids = evidence_ids_of(db, report.source_id)
            db.commit()
        if llm is not None and report.source_created:
            charged = _model_rationale(engine, llm, source, report.source_id, charged)
        return IngestOutcome(evidence_ids=ids, budget=charged)

    return ingest


def _model_rationale(
    engine: Engine, llm: LLMClient, source: Source, source_id: UUID, budget: Budget
) -> Budget:
    """Store the model's rationale for an unrated source. The tier is never changed.

    Runs after the commit, so no database transaction is open during the model call.
    """
    credibility, budget = assess_source(source, client=llm, budget=budget)
    if credibility.model_rationale:
        with Session(engine) as db:
            row = db.get(SourceRow, source_id)
            if row is not None:
                row.credibility_rationale = credibility.rationale
            db.commit()
    return budget


def evidence_ids_of(db: Session, source_id: UUID) -> tuple[UUID, ...]:
    rows: Sequence[UUID] = db.scalars(
        select(EvidenceRow.id).where(EvidenceRow.source_id == source_id)
    ).all()
    return tuple(rows)
