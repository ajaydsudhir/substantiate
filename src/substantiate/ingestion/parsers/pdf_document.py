"""One PDF into stored evidence: text, tables, figures, and page images.

Combines the Docling extractors (commits 94, 96, 97) into one element list.
Table cells keep their parent link, remapped to the combined list. Figures with
text get a PNG crop in the page store. Figures with no text are not stored,
because there is nothing to search or describe yet.

Docling is in the optional `ml` group. This module is imported only where that
group is installed.
"""

import io
from collections.abc import Sequence
from dataclasses import dataclass, replace
from typing import Protocol
from uuid import UUID

import pypdfium2 as pdfium
from sqlalchemy.orm import Session

from substantiate.domain.evidence import Source
from substantiate.ingestion.elements import Element
from substantiate.ingestion.embedding import Embedder
from substantiate.ingestion.page_store import PAGE_RENDER_SCALE, PageStore
from substantiate.ingestion.pages import PageRoute, route_pages
from substantiate.ingestion.parsers.pdf import (
    PdfParseError,
    convert_pdf,
    text_elements,
)
from substantiate.ingestion.parsers.pdf_figures import figure_elements
from substantiate.ingestion.parsers.pdf_tables import table_elements
from substantiate.ingestion.pipeline import IngestReport, ingest_elements


@dataclass(frozen=True)
class ParsedPdf:
    elements: list[Element]
    crops: dict[int, bytes]  # element index -> PNG crop, for figures with text
    page_count: int
    routes: PageRoute


class PdfParser(Protocol):
    """Turns PDF bytes into elements, page routes and figure crops (ADR 0006).

    Docling is the implementation. Another parser implements this method and is
    passed to `ingest_pdf`; ingestion does not change.
    """

    def parse(self, body: bytes, name: str) -> ParsedPdf: ...


class DoclingParser:
    """The PdfParser backed by Docling (see `parse_pdf`)."""

    def parse(self, body: bytes, name: str) -> ParsedPdf:
        return parse_pdf(body, name)


def parse_pdf(body: bytes, name: str = "document.pdf") -> ParsedPdf:
    """Parse PDF bytes into one element list. Raises PdfParseError when unreadable."""
    document = convert_pdf(body, name)
    texts = text_elements(document)
    tables = table_elements(document)
    figures = figure_elements(document, body)

    elements: list[Element] = list(texts)
    offset = len(elements)
    for table in tables:
        parent = None if table.parent is None else table.parent + offset
        elements.append(replace(table, parent=parent))

    crops: dict[int, bytes] = {}
    for figure in figures:
        if not figure.element.text.strip():
            continue
        if figure.image_png is not None:
            crops[len(elements)] = figure.image_png
        elements.append(figure.element)

    page_count = document.num_pages()
    return ParsedPdf(
        elements=elements,
        crops=crops,
        page_count=page_count,
        routes=route_pages(page_count, elements),
    )


class StoredPdfReader:
    """Reads a PDF found on the web: count its pages, then store it via ingest_pdf.

    Used by the web ingest. Every failure surfaces as PdfParseError, so the caller
    records a gap and never sees a library-specific exception.
    """

    def __init__(self, store: PageStore, parser: PdfParser | None = None) -> None:
        self._store = store
        self._parser = parser

    def page_count(self, body: bytes) -> int:
        try:
            return len(pdfium.PdfDocument(body))
        except pdfium.PdfiumError as error:
            raise PdfParseError(str(error)) from error

    def ingest(
        self, session: Session, source: Source, body: bytes, embedder: Embedder
    ) -> IngestReport:
        try:
            return ingest_pdf(
                session,
                source=source,
                body=body,
                store=self._store,
                embedder=embedder,
                parser=self._parser,
            )
        except pdfium.PdfiumError as error:
            raise PdfParseError(str(error)) from error


def render_pages(body: bytes, scale: float = PAGE_RENDER_SCALE) -> list[bytes]:
    """PNG of every page, in order. Used when the archive ships PDFs, not images."""
    pdf = pdfium.PdfDocument(body)
    pages: list[bytes] = []
    for index in range(len(pdf)):
        image = pdf[index].render(scale=scale).to_pil()
        buffer = io.BytesIO()
        image.save(buffer, format="PNG")
        pages.append(buffer.getvalue())
    return pages


def ingest_pdf(
    session: Session,
    *,
    source: Source,
    body: bytes,
    store: PageStore,
    embedder: Embedder,
    extraction_method: str = "docling",
    page_images: Sequence[bytes] | None = None,
    parser: PdfParser | None = None,
    session_id: UUID | None = None,
) -> IngestReport:
    """Store page images and crops, then ingest the parsed elements of one PDF.

    `page_images` may be given when the caller already has them (for example,
    a dataset that ships page images). Otherwise pages are rendered here.
    `parser` defaults to DoclingParser.
    """
    parsed = (parser or DoclingParser()).parse(body, name=f"{source.id}.pdf")
    images = list(page_images) if page_images is not None else render_pages(body)
    page_paths = {
        number: store.save_page(source.id, number, png)
        for number, png in enumerate(images, start=1)
    }

    stored: list[Element] = []
    for index, element in enumerate(parsed.elements):
        png = parsed.crops.get(index)
        if png is not None:
            element = replace(element, image_path=store.save_crop(source.id, png))
        elif element.page is not None:
            element = replace(element, image_path=page_paths.get(element.page))
        stored.append(element)

    return ingest_elements(
        session,
        source=source,
        elements=stored,
        extraction_method=extraction_method,
        embedder=embedder,
        session_id=session_id,
    )
