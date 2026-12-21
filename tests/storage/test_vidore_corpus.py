from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from substantiate.ingestion.page_store import PageStore
from substantiate.ingestion.vidore_corpus import ingest_corpus
from substantiate.storage.orm import EMBEDDING_DIMENSION, EvidenceRow

PNG = b"\x89PNG\r\n\x1a\n" + b"page-image"
IMAGE_TYPE = pa.struct([("bytes", pa.binary()), ("path", pa.string())])


class CountingEmbedder:
    dimension = EMBEDDING_DIMENSION

    def __init__(self) -> None:
        self.texts: list[str] = []

    def embed(self, texts: Any) -> list[list[float]]:
        self.texts.extend(texts)
        return [[1.0] + [0.0] * (EMBEDDING_DIMENSION - 1) for _ in texts]


def _write_corpus(root: Path, pages: list[dict[str, Any]]) -> Path:
    corpus = root / "corpus"
    corpus.mkdir(parents=True)
    table = pa.table(
        {
            "corpus_id": pa.array(range(len(pages)), pa.int64()),
            "doc_id": pa.array([p["doc_id"] for p in pages], pa.string()),
            "page_number_in_doc": pa.array([p["page"] for p in pages], pa.int64()),
            "markdown": pa.array([p["markdown"] for p in pages], pa.string()),
            "image": pa.array(
                [{"bytes": PNG, "path": None} for _ in pages], IMAGE_TYPE
            ),
        }
    )
    pq.write_table(table, corpus / "part-0.parquet")
    return corpus


def _write_metadata(root: Path, docs: list[tuple[str, str]]) -> Path:
    metadata = root / "metadata"
    metadata.mkdir()
    table = pa.table(
        {
            "doc_id": pa.array([d for d, _ in docs], pa.string()),
            "url": pa.array([u for _, u in docs], pa.string()),
            "doc_type": pa.array(["report" for _ in docs], pa.string()),
            "license": pa.array(["Public Domain" for _ in docs], pa.string()),
        }
    )
    pq.write_table(table, metadata / "meta.parquet")
    return metadata


@pytest.fixture
def corpus_root(tmp_path: Path) -> Path:
    pages = [
        {"doc_id": "alpha_2024", "page": 0, "markdown": "Alpha revenue grew."},
        {"doc_id": "alpha_2024", "page": 1, "markdown": "Alpha costs were flat."},
        {"doc_id": "beta_2024", "page": 0, "markdown": "Beta margins widened."},
        {"doc_id": "beta_2024", "page": 1, "markdown": "   "},
    ]
    _write_corpus(tmp_path, pages)
    _write_metadata(
        tmp_path,
        [
            ("alpha_2024", "https://example.org/alpha"),
            ("beta_2024", "https://example.org/beta"),
        ],
    )
    return tmp_path


def test_documents_pages_and_counts_are_ingested(
    migrated_engine: Engine, corpus_root: Path
) -> None:
    store = PageStore(corpus_root / "pages")

    counts = ingest_corpus(
        migrated_engine,
        corpus_dir=corpus_root / "corpus",
        metadata_dir=corpus_root / "metadata",
        store=store,
        embedder=CountingEmbedder(),
    )

    assert counts.documents == 2
    assert counts.pages == 4
    assert counts.evidence_created == 3  # the blank page has no text
    assert counts.licences == {"Public Domain": 2}


def test_page_numbers_are_one_based_and_images_resolve(
    migrated_engine: Engine, corpus_root: Path
) -> None:
    store = PageStore(corpus_root / "pages")
    ingest_corpus(
        migrated_engine,
        corpus_dir=corpus_root / "corpus",
        metadata_dir=corpus_root / "metadata",
        store=store,
        embedder=CountingEmbedder(),
    )

    with Session(migrated_engine) as session:
        rows = session.scalars(select(EvidenceRow)).all()
        assert sorted({r.location["page"] for r in rows}) == [1, 2]
        for row in rows:
            image = store.resolve(row.location["image_path"])
            assert image.read_bytes() == PNG


def test_second_run_adds_nothing(migrated_engine: Engine, corpus_root: Path) -> None:
    store = PageStore(corpus_root / "pages")
    arguments = {
        "corpus_dir": corpus_root / "corpus",
        "metadata_dir": corpus_root / "metadata",
        "store": store,
    }
    ingest_corpus(migrated_engine, embedder=CountingEmbedder(), **arguments)

    embedder = CountingEmbedder()
    counts = ingest_corpus(migrated_engine, embedder=embedder, **arguments)

    assert counts.evidence_created == 0
    assert embedder.texts == []


def test_document_without_metadata_is_refused(
    migrated_engine: Engine, tmp_path: Path
) -> None:
    _write_corpus(tmp_path, [{"doc_id": "orphan", "page": 0, "markdown": "Text."}])
    metadata = tmp_path / "metadata"
    metadata.mkdir()
    pq.write_table(
        pa.table(
            {
                "doc_id": pa.array(["someone_else"], pa.string()),
                "url": pa.array(["https://example.org/x"], pa.string()),
                "doc_type": pa.array(["report"], pa.string()),
                "license": pa.array(["Public Domain"], pa.string()),
            }
        ),
        metadata / "meta.parquet",
    )

    with pytest.raises(ValueError, match="no metadata row"):
        ingest_corpus(
            migrated_engine,
            corpus_dir=tmp_path / "corpus",
            metadata_dir=metadata,
            store=PageStore(tmp_path / "pages"),
            embedder=CountingEmbedder(),
        )
