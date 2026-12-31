"""Stored snapshots of web sources, served through their evidence (task 10.8)."""

import hashlib
from collections.abc import Iterator
from datetime import date
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from substantiate.api.app import create_app
from substantiate.domain.enums import Modality, SourceType
from substantiate.domain.evidence import Evidence, Location, Source, content_hash
from substantiate.ingestion.page_store import PageStore
from substantiate.storage.orm import EvidenceRow
from substantiate.storage.repositories import EvidenceRepository, SourceRepository

PAGE = b"<html><body><p>Tool X returns JSON.</p></body></html>"
PASSAGE = "Tool X returns JSON."


@pytest.fixture
def store(tmp_path: Path) -> PageStore:
    return PageStore(tmp_path / "pages")


@pytest.fixture
def client(migrated_engine: Engine, store: PageStore) -> Iterator[TestClient]:
    app = create_app(engine=migrated_engine, page_store=store)
    with TestClient(app) as test_client:
        yield test_client


def _web_evidence(
    engine: Engine, store: PageStore, *, snapshot: bytes | None = PAGE
) -> UUID:
    """A web source with one passage. With bytes, its snapshot hash is set and the bytes
    are written; with None, neither is done."""
    source = Source(
        id=uuid4(),
        source_type=SourceType.OFFICIAL_DOCUMENTATION,
        origin="https://docs.example.org/tool-x",
        published_on=date(2026, 1, 5),
        snapshot_sha256=hashlib.sha256(PAGE).hexdigest()
        if snapshot is not None
        else None,
    )
    evidence = Evidence(
        id=uuid4(),
        source_id=source.id,
        content=PASSAGE,
        modality=Modality.TEXT,
        location=Location(section="Docs"),
        extraction_method="html",
        content_hash=content_hash(PASSAGE),
    )
    with Session(engine) as db:
        SourceRepository(db).get_or_add(source)
        EvidenceRepository(db).get_or_add(evidence)
        db.commit()
    if snapshot is not None:
        store.save_snapshot(source.id, snapshot, "html")
    return evidence.id


def test_the_snapshot_is_served_as_inert_bytes(
    client: TestClient, migrated_engine: Engine, store: PageStore
) -> None:
    evidence_id = _web_evidence(migrated_engine, store)

    response = client.get(f"/v1/evidence/{evidence_id}/snapshot")

    assert response.status_code == 200
    assert response.content == PAGE
    assert response.headers["content-type"].startswith("text/plain")
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["content-disposition"].startswith("attachment")


def test_evidence_links_to_its_snapshot_and_keeps_the_original_url(
    client: TestClient, migrated_engine: Engine, store: PageStore
) -> None:
    evidence_id = _web_evidence(migrated_engine, store)

    source = client.get(f"/v1/evidence/{evidence_id}").json()["source"]

    assert source["origin"] == "https://docs.example.org/tool-x"
    assert source["snapshot_url"] == f"/v1/evidence/{evidence_id}/snapshot"


def test_a_source_without_a_snapshot_has_no_link_and_no_bytes(
    client: TestClient, migrated_engine: Engine, store: PageStore
) -> None:
    evidence_id = _web_evidence(migrated_engine, store, snapshot=None)

    body = client.get(f"/v1/evidence/{evidence_id}").json()

    assert body["source"]["snapshot_url"] is None
    assert client.get(f"/v1/evidence/{evidence_id}/snapshot").status_code == 404


def test_a_snapshot_changed_on_disk_is_refused(
    client: TestClient, migrated_engine: Engine, store: PageStore
) -> None:
    evidence_id = _web_evidence(migrated_engine, store)
    stored = store.find_snapshot(_source_of(migrated_engine, evidence_id))
    assert stored is not None
    stored.write_bytes(b"<html>changed</html>")

    response = client.get(f"/v1/evidence/{evidence_id}/snapshot")

    assert response.status_code == 409
    assert response.json()["detail"] == "snapshot does not match its recorded hash"


def test_a_missing_snapshot_file_gives_no_link(
    client: TestClient, migrated_engine: Engine, store: PageStore
) -> None:
    evidence_id = _web_evidence(migrated_engine, store)
    stored = store.find_snapshot(_source_of(migrated_engine, evidence_id))
    assert stored is not None
    stored.unlink()

    body = client.get(f"/v1/evidence/{evidence_id}").json()

    assert body["source"]["snapshot_url"] is None
    assert client.get(f"/v1/evidence/{evidence_id}/snapshot").status_code == 404


def test_unknown_evidence_is_404(client: TestClient) -> None:
    assert client.get(f"/v1/evidence/{uuid4()}/snapshot").status_code == 404


def _source_of(engine: Engine, evidence_id: UUID) -> UUID:
    with Session(engine) as db:
        return db.scalars(
            select(EvidenceRow.source_id).where(EvidenceRow.id == evidence_id)
        ).one()
