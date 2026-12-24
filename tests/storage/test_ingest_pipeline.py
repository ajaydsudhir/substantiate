from collections.abc import Iterator, Sequence
from uuid import uuid4

import pytest
from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session

from substantiate.domain.enums import Modality, SourceType
from substantiate.domain.evidence import Source
from substantiate.ingestion.elements import Element
from substantiate.ingestion.pipeline import ingest_elements
from substantiate.storage.orm import (
    EMBEDDING_DIMENSION,
    EvidenceOccurrenceRow,
    EvidenceRow,
    SourceRow,
)


class CountingEmbedder:
    dimension = EMBEDDING_DIMENSION

    def __init__(self) -> None:
        self.texts: list[str] = []

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        self.texts.extend(texts)
        return [[1.0] + [0.0] * (EMBEDDING_DIMENSION - 1) for _ in texts]


@pytest.fixture
def session(migrated_engine: Engine) -> Iterator[Session]:
    with Session(migrated_engine) as db:
        yield db
        db.rollback()


def _source(origin: str) -> Source:
    return Source(id=uuid4(), source_type=SourceType.OTHER, origin=origin)


def _document() -> list[Element]:
    return [
        Element(
            "Revenue rose twelve percent.", Modality.TEXT, section="Results", page=1
        ),
        Element("Model | Score\nAlpha | 0.71", Modality.TABLE, section="T", page=2),
        Element("Alpha", Modality.TABLE, section="T", page=2, parent=1),
        Element("0.71", Modality.TABLE, section="T", page=2, parent=1),
    ]


def _count(session: Session) -> int:
    return session.scalar(select(func.count()).select_from(EvidenceRow)) or 0


def test_first_ingest_creates_source_and_evidence_rows(session: Session) -> None:
    embedder = CountingEmbedder()

    report = ingest_elements(
        session,
        source=_source("https://example.org/report-a"),
        elements=_document(),
        extraction_method="test",
        embedder=embedder,
    )
    session.flush()

    assert report.source_created is True
    assert report.evidence_created == report.units == _count(session)
    assert session.get(SourceRow, report.source_id) is not None
    assert len(embedder.texts) == report.evidence_created


def test_second_ingest_of_the_same_document_changes_nothing(session: Session) -> None:
    first_embedder = CountingEmbedder()
    ingest_elements(
        session,
        source=_source("https://example.org/report-b"),
        elements=_document(),
        extraction_method="test",
        embedder=first_embedder,
    )
    session.flush()
    rows_before = _count(session)

    second_embedder = CountingEmbedder()
    report = ingest_elements(
        session,
        source=_source("https://example.org/report-b"),
        elements=_document(),
        extraction_method="test",
        embedder=second_embedder,
    )
    session.flush()

    assert report.source_created is False
    assert report.evidence_created == 0
    assert second_embedder.texts == []
    assert _count(session) == rows_before


def test_child_cell_points_at_its_table_row(session: Session) -> None:
    report = ingest_elements(
        session,
        source=_source("https://example.org/report-c"),
        elements=_document(),
        extraction_method="test",
        embedder=CountingEmbedder(),
    )
    session.flush()

    table = session.scalars(
        select(EvidenceRow).where(EvidenceRow.content == "Model | Score\nAlpha | 0.71")
    ).one()
    cell = session.scalars(
        select(EvidenceRow).where(EvidenceRow.content == "0.71")
    ).one()
    assert cell.parent_element_id == table.id
    assert report.evidence_created == report.units


def test_passage_already_stored_from_another_source_is_reused(session: Session) -> None:
    ingest_elements(
        session,
        source=_source("https://example.org/mirror-original"),
        elements=[Element("Shared passage.", Modality.TEXT, section="S")],
        extraction_method="test",
        embedder=CountingEmbedder(),
    )
    session.flush()
    embedder = CountingEmbedder()

    report = ingest_elements(
        session,
        source=_source("https://example.org/mirror-copy"),
        elements=[Element("Shared   passage.", Modality.TEXT, section="S")],
        extraction_method="test",
        embedder=embedder,
    )
    session.flush()

    assert report.evidence_created == 0
    assert report.evidence_reused == 1
    assert embedder.texts == []


def test_same_sentence_twice_in_one_document_is_stored_once(session: Session) -> None:
    embedder = CountingEmbedder()
    report = ingest_elements(
        session,
        source=_source("https://example.org/repeats"),
        elements=[
            Element("Repeated line.", Modality.TEXT, section="A"),
            Element("Repeated line.", Modality.TEXT, section="B"),
        ],
        extraction_method="test",
        embedder=embedder,
    )
    session.flush()

    assert report.evidence_created == 1
    assert report.evidence_reused == 1
    assert embedder.texts == ["Repeated line."]


def test_element_image_path_is_stored_in_the_evidence_location(
    session: Session,
) -> None:
    report = ingest_elements(
        session,
        source=_source("https://example.org/figures"),
        elements=[
            Element(
                "Figure 2: accuracy by model.",
                Modality.FIGURE,
                section="Results",
                page=2,
                image_path="figures/abc/crop-1.png",
            )
        ],
        extraction_method="test",
        embedder=CountingEmbedder(),
    )
    session.flush()

    row = session.scalars(
        select(EvidenceRow).where(EvidenceRow.content == "Figure 2: accuracy by model.")
    ).one()
    assert row.location["image_path"] == "figures/abc/crop-1.png"
    assert report.evidence_created == 1


def test_repeated_passage_keeps_every_place_and_reingest_adds_none(
    session: Session,
) -> None:
    original = _source("https://example.org/places-original")
    copy = _source("https://example.org/places-copy")

    def ingest(source: Source, page: int) -> None:
        ingest_elements(
            session,
            source=source,
            elements=[Element("Repeated passage.", Modality.TEXT, page=page)],
            extraction_method="test",
            embedder=CountingEmbedder(),
        )
        session.flush()

    ingest(original, page=1)
    ingest(copy, page=4)  # same text, other source: reused, one more place
    ingest(original, page=7)  # same text, same source, other page: one more place
    ingest(original, page=1)  # re-ingest of page 1: nothing new

    assert session.scalar(select(func.count()).select_from(EvidenceRow)) == 1
    places = session.scalars(select(EvidenceOccurrenceRow)).all()
    assert len(places) == 3
    assert {(p.source_id, p.location["page"]) for p in places} == {
        (original.id, 1),
        (copy.id, 4),
        (original.id, 7),
    }


def test_same_text_twice_on_one_page_is_two_places(session: Session) -> None:
    source = _source("https://example.org/twice-on-page")
    element = Element("Repeated line.", Modality.TEXT, page=2)
    ingest_elements(
        session,
        source=source,
        elements=[element, Element("Between.", Modality.TEXT, page=2), element],
        extraction_method="test",
        embedder=CountingEmbedder(),
    )
    session.flush()

    places = session.scalars(
        select(EvidenceOccurrenceRow).where(
            EvidenceOccurrenceRow.source_id == source.id
        )
    ).all()
    assert len(places) == 3  # two units share one row, each at its own position


def test_reingest_with_jittered_bbox_adds_no_places(session: Session) -> None:
    source = _source("https://example.org/jitter")

    def ingest(x0: float) -> None:
        ingest_elements(
            session,
            source=source,
            elements=[
                Element("Boxed text.", Modality.TEXT, page=1, bbox=(x0, 1, 9, 2))
            ],
            extraction_method="test",
            embedder=CountingEmbedder(),
        )
        session.flush()

    ingest(55.2999)
    ingest(55.3001)  # parser boxes differ by a fraction of a point between runs

    count = session.scalar(
        select(func.count())
        .select_from(EvidenceOccurrenceRow)
        .where(EvidenceOccurrenceRow.source_id == source.id)
    )
    assert count == 1
