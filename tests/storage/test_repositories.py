from collections.abc import Iterator
from uuid import uuid4

import pytest
from sqlalchemy import Engine, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from substantiate.domain.enums import Modality, SourceTier, SourceType
from substantiate.domain.evidence import (
    BoundingBox,
    Evidence,
    Location,
    Source,
    content_hash,
)
from substantiate.storage.orm import EvidenceRow, SourceRow
from substantiate.storage.repositories import EvidenceRepository, SourceRepository


@pytest.fixture
def session(migrated_engine: Engine) -> Iterator[Session]:
    with Session(migrated_engine) as db:
        yield db
        db.rollback()


def _source(origin: str = "10.1000/abc") -> Source:
    return Source(
        id=uuid4(),
        source_type=SourceType.PEER_REVIEWED_PAPER,
        origin=origin,
        publisher="Journal",
    )


def _evidence(source: Source, text: str = "Revenue rose 12 percent.") -> Evidence:
    return Evidence(
        id=uuid4(),
        source_id=source.id,
        content=text,
        modality=Modality.TABLE,
        location=Location(page=4, section="Results"),
        bbox=BoundingBox(x0=10, y0=20, x1=300, y1=80),
        extraction_method="docling",
        content_hash=content_hash(text),
    )


def test_source_round_trips_and_stores_its_tier(session: Session) -> None:
    source = _source()

    stored, created = SourceRepository(session).get_or_add(source)
    session.flush()

    assert created is True
    assert SourceRepository(session).get(source.id) == stored
    row = session.get(SourceRow, source.id)
    assert row is not None
    assert row.credibility_tier == SourceTier.PRIMARY.value
    assert row.lineage_key == "doi:10.1000/abc"


def test_same_origin_is_stored_once(session: Session) -> None:
    repo = SourceRepository(session)
    first, _ = repo.get_or_add(_source("10.1000/abc"))

    second, created = repo.get_or_add(_source("https://doi.org/10.1000/ABC"))

    assert created is False
    assert second.id == first.id
    assert session.scalar(select(func.count()).select_from(SourceRow)) == 1


def test_evidence_round_trips_with_location_and_bbox(session: Session) -> None:
    source, _ = SourceRepository(session).get_or_add(_source())
    evidence = _evidence(source)

    stored, created = EvidenceRepository(session).get_or_add(evidence)
    session.flush()

    assert created is True
    assert EvidenceRepository(session).get(evidence.id) == stored
    assert stored.bbox == BoundingBox(x0=10, y0=20, x1=300, y1=80)


def test_repeated_content_hash_returns_the_first_copy(session: Session) -> None:
    source, _ = SourceRepository(session).get_or_add(_source())
    repo = EvidenceRepository(session)
    first, _ = repo.get_or_add(_evidence(source))

    # Same text, new id: a mirror of the same passage.
    second, created = repo.get_or_add(_evidence(source))

    assert created is False
    assert second.id == first.id
    assert session.scalar(select(func.count()).select_from(EvidenceRow)) == 1


def test_evidence_with_unknown_source_is_rejected(session: Session) -> None:
    orphan = _evidence(_source("https://example.org/never-stored"))

    with pytest.raises(IntegrityError):
        EvidenceRepository(session).get_or_add(orphan)
