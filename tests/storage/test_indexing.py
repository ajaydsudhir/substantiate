from collections.abc import Iterator
from uuid import uuid4

import pytest
from sqlalchemy import Engine, select, text
from sqlalchemy.orm import Session

from substantiate.domain.enums import Modality, SourceType
from substantiate.domain.evidence import Evidence as EvidenceModel
from substantiate.domain.evidence import Location, Source, content_hash
from substantiate.storage.orm import EMBEDDING_DIMENSION, EvidenceRow
from substantiate.storage.repositories import EvidenceRepository, SourceRepository


@pytest.fixture
def session(migrated_engine: Engine) -> Iterator[Session]:
    with Session(migrated_engine) as db:
        yield db
        db.rollback()


def _unit(index: int, value: float = 1.0) -> list[float]:
    vector = [0.0] * EMBEDDING_DIMENSION
    vector[index] = value
    return vector


def _store(session: Session, text_value: str, embedding: list[float]) -> EvidenceModel:
    source = Source(
        id=uuid4(),
        source_type=SourceType.OFFICIAL_REPORT,
        origin=f"https://example.org/{uuid4()}",
    )
    stored_source, _ = SourceRepository(session).get_or_add(source)
    evidence = EvidenceModel(
        id=uuid4(),
        source_id=stored_source.id,
        content=text_value,
        modality=Modality.TEXT,
        location=Location(page=1, section="Results"),
        extraction_method="test",
        content_hash=content_hash(text_value),
    )
    stored, _ = EvidenceRepository(session).get_or_add(evidence, embedding)
    session.flush()
    return stored


def test_embedding_is_stored_with_the_evidence_row(session: Session) -> None:
    stored = _store(session, "Revenue rose twelve percent.", _unit(0))

    row = session.get(EvidenceRow, stored.id)
    assert row is not None
    assert row.embedding is not None
    assert len(row.embedding) == EMBEDDING_DIMENSION
    assert row.embedding[0] == pytest.approx(1.0)


def test_nearest_neighbour_query_returns_the_closest_stored_vector(
    session: Session,
) -> None:
    near = _store(session, "Revenue rose.", _unit(0))
    _store(session, "Costs fell.", _unit(1))
    query = _unit(0, 0.9)
    query[1] = 0.1

    nearest = session.scalars(
        select(EvidenceRow)
        .order_by(EvidenceRow.embedding.cosine_distance(query))
        .limit(1)
    ).one()

    assert nearest.id == near.id


def test_full_text_index_matches_stored_content(session: Session) -> None:
    match = _store(session, "Quarterly revenue rose sharply.", _unit(2))
    _store(session, "Staff numbers were unchanged.", _unit(3))

    hits = session.scalars(
        text(
            "SELECT id FROM persistent.evidence "
            "WHERE to_tsvector('english', content) @@ "
            "plainto_tsquery('english', 'revenue')"
        )
    ).all()

    assert hits == [match.id]


def test_vector_and_text_indexes_exist(session: Session) -> None:
    rows = session.execute(
        text(
            "SELECT indexname, indexdef FROM pg_indexes "
            "WHERE schemaname = 'persistent' AND tablename = 'evidence'"
        )
    ).all()
    definitions = {name: definition for name, definition in rows}

    assert "hnsw" in definitions["ix_evidence_embedding_hnsw"]
    assert "gin" in definitions["ix_evidence_content_fts"]


def test_wrong_embedding_size_is_refused(session: Session) -> None:
    source = Source(
        id=uuid4(),
        source_type=SourceType.OTHER,
        origin=f"https://example.org/{uuid4()}",
    )
    stored_source, _ = SourceRepository(session).get_or_add(source)
    evidence = EvidenceModel(
        id=uuid4(),
        source_id=stored_source.id,
        content="Some passage.",
        modality=Modality.TEXT,
        location=Location(page=1),
        extraction_method="test",
        content_hash=content_hash("Some passage."),
    )

    with pytest.raises(ValueError, match="expected 1024"):
        EvidenceRepository(session).get_or_add(evidence, [0.1, 0.2])
