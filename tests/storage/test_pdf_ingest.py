"""One real UniDoc finance PDF through ingest_pdf into Postgres.

Needs the local UniDoc archive (data/raw/unidoc-finance-pdfs) and the ml group,
so it is skipped elsewhere.
"""

from collections.abc import Iterator, Sequence
from pathlib import Path
from uuid import uuid4

import pytest
from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session

pytest.importorskip("docling", reason="needs the ml dependency group")

from substantiate.domain.enums import SourceType  # noqa: E402
from substantiate.domain.evidence import Source  # noqa: E402
from substantiate.ingestion.page_store import PageStore  # noqa: E402
from substantiate.ingestion.parsers.pdf_document import (  # noqa: E402
    ingest_pdf,
    render_pages,
)
from substantiate.ingestion.unidoc_corpus import (  # noqa: E402
    extract_pdfs,
    referenced_pages,
)
from substantiate.storage.orm import (  # noqa: E402
    EMBEDDING_DIMENSION,
    EvidenceOccurrenceRow,
    EvidenceRow,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
UNIDOC = REPO_ROOT / "data" / "raw" / "unidoc-finance-pdfs"


class FixedEmbedder:
    dimension = EMBEDDING_DIMENSION

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        return [[1.0] + [0.0] * (EMBEDDING_DIMENSION - 1) for _ in texts]


@pytest.fixture
def first_pdf(tmp_path: Path) -> Iterator[tuple[str, bytes]]:
    archive = UNIDOC / "finance_pdfs.tar.gz"
    parquet = sorted((UNIDOC / "data").glob("finance-*.parquet"))
    if not archive.exists() or not parquet:
        pytest.skip("UniDoc finance archive not downloaded")
    doc_id = sorted(referenced_pages(parquet))[0]
    out = tmp_path / "pdfs"
    extract_pdfs(archive, [doc_id], out)
    yield doc_id, (out / f"{doc_id}.pdf").read_bytes()


def _source(doc_id: str) -> Source:
    return Source(
        id=uuid4(),
        source_type=SourceType.OTHER,
        origin=f"test://unidoc/{doc_id}",
    )


def test_pdf_stores_elements_pages_and_locations(
    migrated_engine: Engine, first_pdf: tuple[str, bytes], tmp_path: Path
) -> None:
    doc_id, body = first_pdf
    store = PageStore(tmp_path / "store")
    with Session(migrated_engine) as session:
        report = ingest_pdf(
            session,
            source=_source(doc_id),
            body=body,
            store=store,
            embedder=FixedEmbedder(),
        )
        session.commit()

    page_count = len(render_pages(body))
    assert report.units > 0
    assert len(list((tmp_path / "store").rglob("page-*.png"))) == page_count
    with Session(migrated_engine) as session:
        rows = session.scalars(select(EvidenceRow)).all()
        assert len(rows) == report.evidence_created
        assert all(row.location.get("page", 0) >= 1 for row in rows)


def test_reingesting_the_same_pdf_adds_nothing(
    migrated_engine: Engine, first_pdf: tuple[str, bytes], tmp_path: Path
) -> None:
    doc_id, body = first_pdf
    store = PageStore(tmp_path / "store")
    source = _source(doc_id)
    counts = []
    for _ in range(2):
        with Session(migrated_engine) as session:
            ingest_pdf(
                session,
                source=source,
                body=body,
                store=store,
                embedder=FixedEmbedder(),
            )
            session.commit()
            counts.append(
                (
                    session.scalar(select(func.count()).select_from(EvidenceRow)),
                    session.scalar(
                        select(func.count()).select_from(EvidenceOccurrenceRow)
                    ),
                )
            )
    assert counts[0] == counts[1]
