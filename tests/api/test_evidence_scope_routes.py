"""Evidence read routes honour session scope: an upload is seen only by its own
session (X-Session-ID); other callers get 404, as for a missing id (task 10.3)."""

from collections.abc import Iterator, Sequence
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from substantiate.api.app import create_app
from substantiate.domain.enums import Modality, SourceType
from substantiate.domain.evidence import Evidence, Location, Source, content_hash
from substantiate.ingestion.elements import Element
from substantiate.ingestion.pipeline import ingest_elements
from substantiate.storage.orm import EMBEDDING_DIMENSION, EvidenceRow

SESSION_HEADER = "X-Session-ID"


class FakeEmbedder:
    dimension = EMBEDDING_DIMENSION

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        return [[1.0] + [0.0] * (EMBEDDING_DIMENSION - 1) for _ in texts]


@pytest.fixture
def client(migrated_engine: Engine) -> Iterator[TestClient]:
    with TestClient(create_app(engine=migrated_engine)) as test_client:
        yield test_client


def _upload(engine: Engine, scope: UUID, text: str) -> str:
    source = Source(
        id=uuid4(), source_type=SourceType.OFFICIAL_REPORT, origin=f"upload:{scope}"
    )
    with Session(engine) as db:
        report = ingest_elements(
            db,
            source=source,
            elements=[Element(text=text, modality=Modality.TEXT, page=1)],
            extraction_method="test",
            embedder=FakeEmbedder(),
            session_id=scope,
        )
        evidence_id = db.scalars(
            select(EvidenceRow.id).where(EvidenceRow.source_id == report.source_id)
        ).one()
        db.commit()
    return str(evidence_id)


def _global(engine: Engine) -> str:
    source = Source(
        id=uuid4(), source_type=SourceType.OFFICIAL_REPORT, origin="10.1000/global-r"
    )
    evidence = Evidence(
        id=uuid4(),
        source_id=source.id,
        content="Global route passage.",
        modality=Modality.TEXT,
        location=Location(page=1),
        extraction_method="test",
        content_hash=content_hash("Global route passage."),
    )
    from substantiate.storage.repositories import EvidenceRepository, SourceRepository

    with Session(engine) as db:
        SourceRepository(db).get_or_add(source)
        EvidenceRepository(db).get_or_add(evidence)
        db.commit()
    return str(evidence.id)


def test_owner_session_reads_its_upload(
    client: TestClient, migrated_engine: Engine
) -> None:
    mine = uuid4()
    evidence_id = _upload(migrated_engine, mine, "Owner reads this.")

    response = client.get(
        f"/v1/evidence/{evidence_id}", headers={SESSION_HEADER: str(mine)}
    )

    assert response.status_code == 200


def test_other_session_gets_404_for_an_upload(
    client: TestClient, migrated_engine: Engine
) -> None:
    evidence_id = _upload(migrated_engine, uuid4(), "Not yours.")

    response = client.get(
        f"/v1/evidence/{evidence_id}", headers={SESSION_HEADER: str(uuid4())}
    )

    assert response.status_code == 404


def test_no_session_gets_404_for_an_upload(
    client: TestClient, migrated_engine: Engine
) -> None:
    evidence_id = _upload(migrated_engine, uuid4(), "Anonymous caller.")

    assert client.get(f"/v1/evidence/{evidence_id}").status_code == 404
    assert client.get(f"/v1/evidence/{evidence_id}/image").status_code == 404
    assert client.get(f"/v1/evidence/{evidence_id}/snapshot").status_code == 404


def test_global_evidence_needs_no_session(
    client: TestClient, migrated_engine: Engine
) -> None:
    evidence_id = _global(migrated_engine)

    assert client.get(f"/v1/evidence/{evidence_id}").status_code == 200
