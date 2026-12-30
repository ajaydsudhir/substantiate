"""Spans are stored per place, snapshot hashes round-trip, and migration back-fills."""

import json
from collections.abc import Iterator
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from pydantic import ValidationError
from sqlalchemy import Engine, select, text
from sqlalchemy.orm import Session

from substantiate.domain.enums import Modality, SourceType
from substantiate.domain.evidence import Evidence as EvidenceModel
from substantiate.domain.evidence import Location, Source, content_hash
from substantiate.domain.spans import CellSpan, CharSpan
from substantiate.storage.orm import EvidenceOccurrenceRow
from substantiate.storage.repositories import EvidenceRepository, SourceRepository

PRE_SPAN_REVISION = "7a1f3c9e2b48"


@pytest.fixture
def session(migrated_engine: Engine) -> Iterator[Session]:
    with Session(migrated_engine) as db:
        yield db
        db.rollback()


def _source(origin: str = "10.1000/spans") -> Source:
    return Source(id=uuid4(), source_type=SourceType.PEER_REVIEWED_PAPER, origin=origin)


def _evidence(source: Source, text_: str = "Revenue rose 12 percent.") -> EvidenceModel:
    return EvidenceModel(
        id=uuid4(),
        source_id=source.id,
        content=text_,
        modality=Modality.TEXT,
        location=Location(page=1),
        extraction_method="test",
        content_hash=content_hash(text_),
    )


def _occurrences(session: Session, evidence_id: object) -> list[EvidenceOccurrenceRow]:
    return list(
        session.scalars(
            select(EvidenceOccurrenceRow)
            .where(EvidenceOccurrenceRow.evidence_id == evidence_id)
            .order_by(EvidenceOccurrenceRow.position)
        )
    )


def test_identical_text_in_two_places_keeps_each_places_span(session: Session) -> None:
    source = _source()
    SourceRepository(session).get_or_add(source)
    repo = EvidenceRepository(session)
    stored, _ = repo.get_or_add(_evidence(source))

    repo.add_occurrence(
        stored.id, source.id, Location(page=4), 0, None, span=CharSpan(start=0, end=5)
    )
    repo.add_occurrence(
        stored.id, source.id, Location(page=9), 1, None, span=CellSpan(ref="B7")
    )

    first, second = _occurrences(session, stored.id)
    assert first.span_kind == "char"
    assert first.span == {"kind": "char", "start": 0, "end": 5}
    assert second.span_kind == "cells"
    assert second.span == {"kind": "cells", "ref": "B7"}


def test_occurrence_without_a_span_stores_nulls(session: Session) -> None:
    source = _source("10.1000/nospan")
    SourceRepository(session).get_or_add(source)
    repo = EvidenceRepository(session)
    stored, _ = repo.get_or_add(_evidence(source, "Nothing cited here."))
    repo.add_occurrence(stored.id, source.id, Location(page=2), 0, None)

    (row,) = _occurrences(session, stored.id)
    assert row.span is None and row.span_kind is None


def test_source_snapshot_hash_round_trips(session: Session) -> None:
    digest = "ab" * 32
    source = Source(
        id=uuid4(),
        source_type=SourceType.OTHER,
        origin="https://example.org/report",
        snapshot_sha256=digest,
    )
    SourceRepository(session).get_or_add(source)
    stored = SourceRepository(session).get(source.id)
    assert stored is not None
    assert stored.snapshot_sha256 == digest


def test_source_snapshot_hash_must_be_a_sha256() -> None:
    with pytest.raises(ValidationError):
        Source(
            id=uuid4(),
            source_type=SourceType.OTHER,
            origin="x",
            snapshot_sha256="not-a-hash",
        )


def test_back_fill_gives_existing_boxed_places_a_page_bbox_span(
    fresh_engine: Engine, alembic_config: Config
) -> None:
    command.upgrade(alembic_config, PRE_SPAN_REVISION)
    source_id, evidence_id = uuid4(), uuid4()
    boxed = {"x0": 1.0, "y0": 2.0, "x1": 30.0, "y1": 40.0}
    with fresh_engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO persistent.sources (id, source_type, origin, lineage_key)"
                " VALUES (:id, 'other', 'vidore://doc', 'vidore://doc')"
            ),
            {"id": source_id},
        )
        conn.execute(
            text(
                "INSERT INTO persistent.evidence (id, source_id, content, modality,"
                " location, extraction_method, content_hash)"
                " VALUES (:id, :src, 'table text', 'table', CAST(:loc AS jsonb),"
                " 'vidore', :hash)"
            ),
            {
                "id": evidence_id,
                "src": source_id,
                "loc": json.dumps({"page": 4}),
                "hash": "c" * 64,
            },
        )
        for position, (page, bbox) in enumerate([(4, boxed), (7, None)]):
            conn.execute(
                text(
                    "INSERT INTO persistent.evidence_occurrences (id, evidence_id,"
                    " source_id, location, position, bbox)"
                    " VALUES (gen_random_uuid(), :ev, :src, CAST(:loc AS jsonb),"
                    " :pos, CAST(:box AS jsonb))"
                ),
                {
                    "ev": evidence_id,
                    "src": source_id,
                    "loc": json.dumps({"page": page}),
                    "pos": position,
                    "box": json.dumps(bbox) if bbox is not None else None,
                },
            )

    command.upgrade(alembic_config, "head")

    with fresh_engine.connect() as conn:
        rows = conn.execute(
            text(
                "SELECT position, span_kind, span FROM persistent.evidence_occurrences"
                " WHERE evidence_id = :ev ORDER BY position"
            ),
            {"ev": evidence_id},
        ).all()
    assert rows[0].span_kind == "page_bbox"
    assert rows[0].span == {"kind": "page_bbox", "page": 4, "bbox": boxed}
    assert rows[1].span_kind is None and rows[1].span is None
