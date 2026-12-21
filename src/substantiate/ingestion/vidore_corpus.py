"""ViDoRe V3 corpus loader: page markdown and page images into the knowledge base.

Reads the parquet export that `substantiate.evaluation.download` writes:
    corpus/*.parquet            doc_id, page_number_in_doc (0-based), markdown, image
    documents_metadata/*.parquet doc_id, url, doc_type, license

The markdown is the dataset's own OCR text, so no OCR runs here (ADR 0007). Each
page is one parser element with its page number and its PNG page image. The
pipeline stores the page image path in every evidence row from that page.

One document is one transaction: a failure leaves the previous documents
committed and the failed one absent.
"""

import uuid
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pyarrow.parquet as pq
import structlog
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from substantiate.domain.enums import Modality, SourceType
from substantiate.domain.evidence import Source
from substantiate.ingestion.elements import Element
from substantiate.ingestion.embedding import Embedder
from substantiate.ingestion.page_store import PageStore
from substantiate.ingestion.pipeline import IngestReport, ingest_elements

DATASET_PREFIX = "vidore-v3"
# Namespace for source ids: the same URL always gives the same id, so page
# images can be written before the source row exists.
SOURCE_NAMESPACE = uuid.uuid5(
    uuid.NAMESPACE_URL, "https://substantiate.invalid/vidore-v3"
)
DOC_TYPES = {
    "report": SourceType.OFFICIAL_REPORT,
    "paper": SourceType.PEER_REVIEWED_PAPER,
    "manual": SourceType.OFFICIAL_DOCUMENTATION,
}

log = structlog.get_logger()


@dataclass(frozen=True)
class DocumentInfo:
    doc_id: str
    url: str
    doc_type: str
    license: str


@dataclass(frozen=True)
class CorpusPage:
    doc_id: str
    page: int  # 1-based
    markdown: str
    png: bytes


@dataclass
class CorpusCounts:
    documents: int = 0
    pages: int = 0
    units: int = 0
    evidence_created: int = 0
    evidence_reused: int = 0
    licences: dict[str, int] = field(default_factory=dict)

    def add(self, report: IngestReport) -> None:
        self.documents += 1
        self.units += report.units
        self.evidence_created += report.evidence_created
        self.evidence_reused += report.evidence_reused


def read_documents(metadata_dir: Path) -> dict[str, DocumentInfo]:
    """Metadata keyed by doc_id. Every corpus document must appear here."""
    documents: dict[str, DocumentInfo] = {}
    for row in _read(metadata_dir, ["doc_id", "url", "doc_type", "license"]):
        info = DocumentInfo(
            doc_id=str(row["doc_id"]),
            url=str(row["url"] or ""),
            doc_type=str(row["doc_type"] or ""),
            license=str(row["license"] or ""),
        )
        documents[info.doc_id] = info
    return documents


def _read(
    folder: Path,
    columns: list[str],
    filters: list[tuple[str, str, str]] | None = None,
) -> list[dict[str, Any]]:
    files = sorted(folder.glob("*.parquet"))
    if not files:
        raise FileNotFoundError(f"no parquet files in {folder}")
    rows: list[dict[str, Any]] = []
    for file in files:
        table = pq.read_table(file, columns=columns, filters=filters)
        rows.extend(table.to_pylist())
    return rows


def corpus_doc_ids(corpus_dir: Path) -> list[str]:
    """Distinct doc ids in the corpus, sorted. Reads only the id column."""
    rows = _read(corpus_dir, ["doc_id"])
    return sorted({str(row["doc_id"]) for row in rows})


def read_document_pages(corpus_dir: Path, doc_id: str) -> Iterator[CorpusPage]:
    """Pages of one document in page order. Only this document's images are read."""
    rows = _read(
        corpus_dir,
        ["doc_id", "page_number_in_doc", "markdown", "image"],
        filters=[("doc_id", "==", doc_id)],
    )
    for row in sorted(rows, key=lambda r: int(r["page_number_in_doc"])):
        image = row["image"] or {}
        png = image.get("bytes")
        if not png:
            raise ValueError(f"{doc_id} page {row['page_number_in_doc']} has no image")
        yield CorpusPage(
            doc_id=doc_id,
            page=int(row["page_number_in_doc"]) + 1,
            markdown=str(row["markdown"] or ""),
            png=bytes(png),
        )


def source_for(info: DocumentInfo) -> Source:
    origin = info.url or f"{DATASET_PREFIX}:{info.doc_id}"
    return Source(
        id=uuid.uuid5(SOURCE_NAMESPACE, origin),
        source_type=DOC_TYPES.get(info.doc_type, SourceType.OTHER),
        origin=origin,
    )


def ingest_document(
    session: Session,
    *,
    info: DocumentInfo,
    pages: list[CorpusPage],
    store: PageStore,
    embedder: Embedder,
) -> IngestReport:
    """Store the page images and ingest the page markdown of one document."""
    source = source_for(info)
    elements: list[Element] = []
    for page in pages:
        image_path = store.save_page(source.id, page.page, page.png)
        text = page.markdown.strip()
        if not text:
            continue
        elements.append(
            Element(
                text=text,
                modality=Modality.TEXT,
                page=page.page,
                image_path=image_path,
            )
        )
    return ingest_elements(
        session,
        source=source,
        elements=elements,
        extraction_method=f"{DATASET_PREFIX}-markdown",
        embedder=embedder,
    )


def ingest_corpus(
    engine: Engine,
    *,
    corpus_dir: Path,
    metadata_dir: Path,
    store: PageStore,
    embedder: Embedder,
) -> CorpusCounts:
    """Ingest every document of the corpus, one committed transaction each."""
    documents = read_documents(metadata_dir)
    counts = CorpusCounts()
    for doc_id in corpus_doc_ids(corpus_dir):
        if doc_id not in documents:
            raise ValueError(f"{doc_id} has no metadata row; refusing to guess its URL")
        info = documents[doc_id]
        pages = list(read_document_pages(corpus_dir, doc_id))
        with Session(engine) as session:
            report = ingest_document(
                session, info=info, pages=pages, store=store, embedder=embedder
            )
            session.commit()
        counts.add(report)
        counts.pages += len(pages)
        counts.licences[info.license] = counts.licences.get(info.license, 0) + 1
        log.info(
            "vidore_document_ingested",
            doc_id=doc_id,
            pages=len(pages),
            units=report.units,
            evidence_created=report.evidence_created,
            evidence_reused=report.evidence_reused,
        )
    log.info(
        "vidore_corpus_ingested",
        documents=counts.documents,
        pages=counts.pages,
        units=counts.units,
        evidence_created=counts.evidence_created,
        evidence_reused=counts.evidence_reused,
    )
    return counts
