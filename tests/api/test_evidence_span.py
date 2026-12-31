"""GET /v1/evidence/{id} carries the span of the passage (task 10.7). Needs Postgres."""

from collections.abc import Iterator
from datetime import date
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from substantiate.api.app import create_app
from substantiate.domain.enums import Modality, SourceType
from substantiate.domain.evidence import Evidence, Location, Source, content_hash
from substantiate.domain.spans import BoundingBox, CellSpan, PageBBoxSpan, Span
from substantiate.storage.orm import EvidenceOccurrenceRow
from substantiate.storage.repositories import EvidenceRepository, SourceRepository


@pytest.fixture
def client(migrated_engine: Engine) -> Iterator[TestClient]:
    with TestClient(create_app(engine=migrated_engine)) as test_client:
        yield test_client


def _store(
    engine: Engine,
    *,
    content: str,
    modality: Modality,
    location: Location,
    spans: list[Span | None],
) -> str:
    """One evidence row with one place per span (None = a place with no span)."""
    source = Source(
        id=uuid4(),
        source_type=SourceType.OFFICIAL_REPORT,
        origin="https://example.com/report",
        published_on=date(2025, 1, 1),
    )
    evidence = Evidence(
        id=uuid4(),
        source_id=source.id,
        content=content,
        modality=modality,
        location=location,
        extraction_method="test",
        content_hash=content_hash(content),
    )
    with Session(engine) as db:
        SourceRepository(db).get_or_add(source)
        repo = EvidenceRepository(db)
        repo.get_or_add(evidence)
        for position, span in enumerate(spans):
            repo.add_occurrence(
                evidence.id,
                source.id,
                location if position == 0 else Location(page=position + 1),
                position,
                None,
                span=span,
            )
        db.commit()
    return str(evidence.id)


def test_a_table_cell_range_is_served_as_the_span(
    client: TestClient, migrated_engine: Engine
) -> None:
    evidence_id = _store(
        migrated_engine,
        content="Alpha | 0.71",
        modality=Modality.TABLE,
        location=Location(section="Results"),
        spans=[CellSpan(ref="A2:B2")],
    )

    body = client.get(f"/v1/evidence/{evidence_id}").json()

    assert body["span"] == {"kind": "cells", "ref": "A2:B2"}


def test_the_span_of_the_first_place_is_served(
    client: TestClient, migrated_engine: Engine
) -> None:
    evidence_id = _store(
        migrated_engine,
        content="Revenue rose.",
        modality=Modality.TEXT,
        location=Location(page=2),
        spans=[
            PageBBoxSpan(page=2, bbox=BoundingBox(x0=1, y0=2, x1=30, y1=4)),
            CellSpan(ref="B3"),
        ],
    )

    body = client.get(f"/v1/evidence/{evidence_id}").json()

    assert body["span"] == {
        "kind": "page_bbox",
        "page": 2,
        "bbox": {"x0": 1.0, "y0": 2.0, "x1": 30.0, "y1": 4.0},
    }


def test_a_transcript_segment_without_a_stored_span_uses_its_time_range(
    client: TestClient, migrated_engine: Engine
) -> None:
    evidence_id = _store(
        migrated_engine,
        content="[12.30-15.20s] We agreed.",
        modality=Modality.TRANSCRIPT,
        location=Location(time_range=(12.3, 15.2)),
        spans=[],
    )

    body = client.get(f"/v1/evidence/{evidence_id}").json()

    assert body["span"] == {"kind": "time", "start": 12.3, "end": 15.2}


def test_a_passage_with_no_span_gives_null(
    client: TestClient, migrated_engine: Engine
) -> None:
    evidence_id = _store(
        migrated_engine,
        content="A plain passage.",
        modality=Modality.TEXT,
        location=Location(section="Intro"),
        spans=[],
    )

    body = client.get(f"/v1/evidence/{evidence_id}").json()

    assert body["span"] is None


def test_a_stored_span_that_no_longer_validates_is_not_served(
    client: TestClient, migrated_engine: Engine
) -> None:
    evidence_id = _store(
        migrated_engine,
        content="Cell text.",
        modality=Modality.TABLE,
        location=Location(section="Results"),
        spans=[CellSpan(ref="B3")],
    )
    with Session(migrated_engine) as db:
        row = db.scalars(
            select(EvidenceOccurrenceRow).where(
                EvidenceOccurrenceRow.evidence_id == UUID(evidence_id)
            )
        ).one()
        row.span = {"kind": "cells", "ref": "not a cell"}
        db.commit()

    body = client.get(f"/v1/evidence/{evidence_id}").json()

    assert body["span"] is None
