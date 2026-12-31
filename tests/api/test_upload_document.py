"""PDF uploads are parsed into the session's passages and served back only to that
session (task 10.3). Docling is replaced by a fake parser: fast and offline."""

from pathlib import Path
from typing import Any
from urllib.parse import quote
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from substantiate.api import uploads as uploads_module
from substantiate.api.app import create_app
from substantiate.domain.enums import Modality
from substantiate.ingestion.elements import Element
from substantiate.ingestion.pipeline import ingest_elements
from substantiate.storage.orm import EMBEDDING_DIMENSION, EvidenceRow, SourceRow

API_KEY = "a" * 40
HEADERS = {"X-API-Key": API_KEY}
KEY = bytes(range(32))
PDF = b"%PDF-1.4\n" + b"0" * 64
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 16


class FakeEmbedder:
    dimension = EMBEDDING_DIMENSION

    def embed(self, texts: Any) -> list[list[float]]:
        return [[1.0] + [0.0] * (EMBEDDING_DIMENSION - 1) for _ in texts]


@pytest.fixture
def fake_pdf_ingest(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    """Record the call and store one passage under the session, as ingest_pdf would."""
    calls: list[dict[str, Any]] = []

    def fake(
        db: Session, *, source: Any, body: bytes, session_id: UUID | None, **_: Any
    ) -> None:
        calls.append({"origin": source.origin, "session_id": session_id, "body": body})
        ingest_elements(
            db,
            source=source,
            elements=[
                Element(text="Parsed upload text.", modality=Modality.TEXT, page=1)
            ],
            extraction_method="fake",
            embedder=FakeEmbedder(),
            session_id=session_id,
        )

    monkeypatch.setattr(uploads_module, "ingest_pdf", fake)
    return calls


def _client(engine: Engine, upload_dir: Path, page_store: Any) -> TestClient:
    app = create_app(
        engine,
        api_keys=frozenset({API_KEY}),
        upload_dir=upload_dir,
        upload_key=KEY,
        upload_embedder=FakeEmbedder(),
        page_store=page_store,
    )
    return TestClient(app)


def _session(client: TestClient) -> str:
    return client.post("/v1/sessions", headers=HEADERS).json()["id"]


def _upload(client: TestClient, session: str, data: bytes, name: str) -> Any:
    return client.post(
        "/v1/uploads",
        headers={
            **HEADERS,
            "X-Session-ID": session,
            "X-Filename": quote(name),
            "Content-Type": "application/octet-stream",
        },
        content=data,
    )


def _page_store(tmp_path: Path) -> Any:
    from substantiate.ingestion.page_store import PageStore

    return PageStore(tmp_path / "pages")


def test_pdf_upload_is_parsed_into_its_session(
    migrated_engine: Engine, tmp_path: Path, fake_pdf_ingest: list[dict[str, Any]]
) -> None:
    client = _client(migrated_engine, tmp_path / "blobs", _page_store(tmp_path))
    session = _session(client)

    response = _upload(client, session, PDF, "report.pdf")

    assert response.status_code == 201
    assert len(fake_pdf_ingest) == 1
    assert fake_pdf_ingest[0]["session_id"] == UUID(session)
    assert fake_pdf_ingest[0]["origin"] == f"upload:{response.json()['sha256']}"


def test_owner_downloads_its_pdf_with_safe_headers(
    migrated_engine: Engine, tmp_path: Path, fake_pdf_ingest: list[dict[str, Any]]
) -> None:
    client = _client(migrated_engine, tmp_path / "blobs", _page_store(tmp_path))
    session = _session(client)
    digest = _upload(client, session, PDF, "report.pdf").json()["sha256"]

    response = client.get(
        f"/v1/uploads/{digest}/document", headers={**HEADERS, "X-Session-ID": session}
    )

    assert response.status_code == 200
    assert response.content == PDF
    assert response.headers["content-type"] == "application/pdf"
    assert response.headers["content-disposition"].startswith("attachment")
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["content-security-policy"] == "sandbox"


def test_other_session_gets_404_for_the_same_bytes(
    migrated_engine: Engine, tmp_path: Path, fake_pdf_ingest: list[dict[str, Any]]
) -> None:
    client = _client(migrated_engine, tmp_path / "blobs", _page_store(tmp_path))
    owner, other = _session(client), _session(client)
    digest = _upload(client, owner, PDF, "report.pdf").json()["sha256"]

    response = client.get(
        f"/v1/uploads/{digest}/document", headers={**HEADERS, "X-Session-ID": other}
    )

    assert response.status_code == 404


def test_bad_digest_and_missing_document_are_404(
    migrated_engine: Engine, tmp_path: Path, fake_pdf_ingest: list[dict[str, Any]]
) -> None:
    client = _client(migrated_engine, tmp_path / "blobs", _page_store(tmp_path))
    session = _session(client)
    headers = {**HEADERS, "X-Session-ID": session}

    assert (
        client.get("/v1/uploads/../../etc/passwd/document", headers=headers).status_code
        == 404
    )
    assert (
        client.get(f"/v1/uploads/{'0' * 64}/document", headers=headers).status_code
        == 404
    )


def test_parsed_pdf_passage_belongs_to_the_session_source(
    migrated_engine: Engine, tmp_path: Path, fake_pdf_ingest: list[dict[str, Any]]
) -> None:
    client = _client(migrated_engine, tmp_path / "blobs", _page_store(tmp_path))
    session = _session(client)
    _upload(client, session, PDF, "report.pdf")

    with Session(migrated_engine) as db:
        source = db.scalars(
            select(SourceRow).where(SourceRow.session_id == UUID(session))
        ).one()
        passage = db.scalars(
            select(EvidenceRow).where(EvidenceRow.source_id == source.id)
        ).one()

    assert passage.session_id == UUID(session)


def test_repeated_upload_in_one_session_keeps_one_source(
    migrated_engine: Engine, tmp_path: Path, fake_pdf_ingest: list[dict[str, Any]]
) -> None:
    client = _client(migrated_engine, tmp_path / "blobs", _page_store(tmp_path))
    session = _session(client)
    _upload(client, session, PDF, "report.pdf")
    _upload(client, session, PDF, "report.pdf")

    with Session(migrated_engine) as db:
        sources = db.scalars(
            select(SourceRow).where(SourceRow.session_id == UUID(session))
        ).all()

    assert len(sources) == 1


def test_closing_the_session_removes_its_page_folders(
    migrated_engine: Engine, tmp_path: Path, fake_pdf_ingest: list[dict[str, Any]]
) -> None:
    pages = _page_store(tmp_path)
    client = _client(migrated_engine, tmp_path / "blobs", pages)
    session = _session(client)
    _upload(client, session, PDF, "report.pdf")
    with Session(migrated_engine) as db:
        source_id = db.scalars(
            select(SourceRow.id).where(SourceRow.session_id == UUID(session))
        ).one()
    page = pages.save_page(source_id, 1, PNG)
    assert (pages.root / page).exists()

    response = client.delete(f"/v1/sessions/{session}", headers=HEADERS)

    assert response.status_code == 200
    assert not (pages.root / str(source_id)).exists()
