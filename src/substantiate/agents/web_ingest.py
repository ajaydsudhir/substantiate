"""Ingest for the search workers: fetch one page, parse it, store it as evidence.

HTML pages and PDFs are read. A PDF longer than MAX_WEB_PDF_PAGES, or one that cannot
be read, raises IngestError, as does any other type, which the worker records as a
gap, so the answer says what could not be read.
"""

import hashlib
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
from substantiate.ingestion.page_store import PageStore
from substantiate.ingestion.parsers.base import ParseError
from substantiate.ingestion.pipeline import IngestReport, ingest_elements
from substantiate.llm.types import LLMClient
from substantiate.retrieval.interfaces import SearchResult
from substantiate.storage.orm import EvidenceRow, SourceRow
from substantiate.verification.credibility import assess_source

HTML_TYPES = ("text/html", "application/xhtml+xml")
PDF_TYPES = ("application/pdf",)
EXTRACTION_METHOD = "html"
# Longer PDFs are refused before parsing. Reading long sources in budgeted windows is
# task 4.4; until then this cap bounds the parse cost of one web page.
MAX_WEB_PDF_PAGES = 300


class PageFetcher(Protocol):
    """What the adapter needs from a fetcher. ingestion.fetcher.Fetcher fits this."""

    def fetch(self, url: str) -> FetchResult: ...


class PdfReader(Protocol):
    """Reads a web PDF. The composition root supplies it, so this module imports no
    docling code. Failures raise ParseError (PdfParseError is one)."""

    def page_count(self, body: bytes) -> int: ...

    def ingest(
        self, session: Session, source: Source, body: bytes, embedder: Embedder
    ) -> IngestReport: ...


def make_web_ingest(
    *,
    engine: Engine,
    fetcher: PageFetcher,
    embedder: Embedder,
    llm: LLMClient | None = None,
    pdf: PdfReader | None = None,
    snapshots: PageStore | None = None,
) -> Ingest:
    """`llm` writes the rationale of a new unrated source. Without it (seeding, which
    makes no paid calls) the rule's rationale is kept. Without `pdf`, PDFs are refused
    as a gap. With `snapshots`, the fetched bytes are kept per new source and their
    hash is recorded on it; without it, no snapshot is kept or claimed."""

    def ingest(result: SearchResult, url: str, budget: Budget) -> IngestOutcome:
        charged = budget.reserve(Usage(calls=1))
        try:
            page = fetcher.fetch(url)
        except FetchError as error:
            raise IngestError(f"fetch failed: {type(error).__name__}") from error
        source = Source(
            id=uuid4(),
            source_type=result.source_type,
            origin=result.origin,
            published_on=result.published_on,
            snapshot_sha256=(
                hashlib.sha256(page.body).hexdigest() if snapshots is not None else None
            ),
        )
        with Session(engine) as db:
            report = _store_page(db, page, source, embedder, pdf)
            if snapshots is not None and report.source_created:
                snapshots.save_snapshot(
                    report.source_id, page.body, _snapshot_extension(page.content_type)
                )
            ids = evidence_ids_of(db, report.source_id)
            db.commit()
        if llm is not None and report.source_created:
            charged = _model_rationale(engine, llm, source, report.source_id, charged)
        return IngestOutcome(evidence_ids=ids, budget=charged)

    return ingest


def _snapshot_extension(content_type: str) -> str:
    return "pdf" if content_type.lower().startswith(PDF_TYPES) else "html"


def _store_page(
    db: Session,
    page: FetchResult,
    source: Source,
    embedder: Embedder,
    pdf: PdfReader | None,
) -> IngestReport:
    kind = page.content_type.lower()
    if kind.startswith(PDF_TYPES):
        report = _store_pdf(db, page.body, source, embedder, pdf)
    elif kind.startswith(HTML_TYPES):
        elements = parse_html(page.body)
        if not elements:
            raise IngestError("page has no text")
        report = ingest_elements(
            db,
            source=source,
            elements=elements,
            extraction_method=EXTRACTION_METHOD,
            embedder=embedder,
        )
    else:
        raise IngestError("page is not HTML or PDF")
    if report.units == 0:
        raise IngestError("page has no text")
    return report


def _store_pdf(
    db: Session,
    body: bytes,
    source: Source,
    embedder: Embedder,
    pdf: PdfReader | None,
) -> IngestReport:
    if pdf is None:
        raise IngestError("PDF reading is not available in this build")
    try:
        pages = pdf.page_count(body)
        if pages > MAX_WEB_PDF_PAGES:
            raise IngestError(
                f"PDF has {pages} pages; the limit is {MAX_WEB_PDF_PAGES}"
            )
        return pdf.ingest(db, source, body, embedder)
    except ParseError as error:
        raise IngestError("PDF is not readable") from error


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
