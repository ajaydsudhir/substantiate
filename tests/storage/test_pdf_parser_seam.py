"""ingest_pdf takes any PdfParser, so a parser is swapped without editing ingestion."""

from collections.abc import Sequence
from pathlib import Path
from uuid import uuid4

import pytest
from sqlalchemy import Engine
from sqlalchemy.orm import Session

pytest.importorskip("docling", reason="needs the ml dependency group")

from substantiate.domain.enums import Modality, SourceType  # noqa: E402
from substantiate.domain.evidence import Source  # noqa: E402
from substantiate.ingestion.elements import Element  # noqa: E402
from substantiate.ingestion.page_store import PageStore  # noqa: E402
from substantiate.ingestion.pages import PageRoute  # noqa: E402
from substantiate.ingestion.parsers.pdf_document import ParsedPdf, ingest_pdf  # noqa: E402
from substantiate.storage.orm import EMBEDDING_DIMENSION  # noqa: E402

PNG = b"\x89PNG\r\n\x1a\n" + b"x" * 8


class FixedEmbedder:
    dimension = EMBEDDING_DIMENSION

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        return [[1.0] + [0.0] * (EMBEDDING_DIMENSION - 1) for _ in texts]


class FakeParser:
    """Any object with the PdfParser method fits the seam."""

    def __init__(self) -> None:
        self.calls: list[str] = []

    def parse(self, body: bytes, name: str) -> ParsedPdf:
        self.calls.append(name)
        element = Element(
            text="Text from the fake parser.", modality=Modality.TEXT, page=1
        )
        return ParsedPdf(
            elements=[element],
            crops={},
            page_count=1,
            routes=PageRoute(text_pages=(1,), image_only_pages=()),
        )


def test_ingest_pdf_stores_what_the_given_parser_returns(
    migrated_engine: Engine, tmp_path: Path
) -> None:
    parser = FakeParser()
    source = Source(
        id=uuid4(), source_type=SourceType.OTHER, origin="https://example.org/p.pdf"
    )

    with Session(migrated_engine) as session:
        report = ingest_pdf(
            session,
            source=source,
            body=b"not read: the fake parser ignores the bytes",
            store=PageStore(tmp_path),
            embedder=FixedEmbedder(),
            page_images=[PNG],
            parser=parser,
        )
        session.commit()

    assert parser.calls == [f"{source.id}.pdf"]
    assert report.units == 1
    assert report.evidence_created == 1
