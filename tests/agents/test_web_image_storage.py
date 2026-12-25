from collections.abc import Iterator, Sequence
from pathlib import Path

import pytest
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from substantiate.agents.web_images import make_image_ingest
from substantiate.domain.enums import Modality
from substantiate.ingestion.page_store import PageStore
from substantiate.retrieval.interfaces import WebImage
from substantiate.storage.repositories import EvidenceRepository

PNG = b"\x89PNG\r\n\x1a\n" + b"fixture pixels"
PAGE = "https://example.org/docs"


@pytest.fixture
def engine(migrated_engine: Engine) -> Iterator[Engine]:
    yield migrated_engine


class FakeEmbedder:
    dimension = 1024

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        return [[1.0] + [0.0] * 1023 for _ in texts]


def test_web_image_is_stored_as_a_figure_with_its_png(
    engine: Engine, tmp_path: Path
) -> None:
    store = PageStore(tmp_path)
    ingest = make_image_ingest(engine=engine, store=store, embedder=FakeEmbedder())
    image = WebImage(
        url="https://example.org/fig1.png", description="Limits table", page_url=PAGE
    )

    evidence_id = ingest(image, PNG)

    with Session(engine) as db:
        evidence = EvidenceRepository(db).get(evidence_id)
    assert evidence is not None
    assert evidence.modality is Modality.FIGURE
    assert evidence.content == "Limits table"
    assert evidence.location.image_path is not None
    assert store.resolve(evidence.location.image_path).read_bytes() == PNG


def test_the_same_image_twice_reuses_its_evidence(
    engine: Engine, tmp_path: Path
) -> None:
    ingest = make_image_ingest(
        engine=engine, store=PageStore(tmp_path), embedder=FakeEmbedder()
    )
    image = WebImage(
        url="https://example.org/fig1.png", description="Limits table", page_url=PAGE
    )

    first = ingest(image, PNG)
    second = ingest(image, PNG)

    assert first == second
