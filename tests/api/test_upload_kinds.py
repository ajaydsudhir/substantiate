"""Uploads of parsed kinds become the session's passages; kinds with no parser are
stored and create no passages (task C.2: every phase 2 text-like upload parses)."""

from pathlib import Path
from typing import Any
from urllib.parse import quote
from uuid import UUID

from fastapi.testclient import TestClient
from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session

from substantiate.api.app import create_app
from substantiate.ingestion.page_store import PageStore
from substantiate.ingestion.parsers.catalog import upload_registry
from substantiate.storage.orm import (
    EMBEDDING_DIMENSION,
    EvidenceOccurrenceRow,
    EvidenceRow,
    SourceRow,
)

API_KEY = "a" * 40
HEADERS = {"X-API-Key": API_KEY}
KEY = bytes(range(32))
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 16


class FakeEmbedder:
    dimension = EMBEDDING_DIMENSION

    def embed(self, texts: Any) -> list[list[float]]:
        return [[1.0] + [0.0] * (EMBEDDING_DIMENSION - 1) for _ in texts]


def _client(engine: Engine, tmp_path: Path) -> TestClient:
    app = create_app(
        engine,
        api_keys=frozenset({API_KEY}),
        upload_dir=tmp_path / "blobs",
        upload_key=KEY,
        upload_embedder=FakeEmbedder(),
        upload_parsers=upload_registry(health_records=False),
        page_store=PageStore(tmp_path / "pages"),
    )
    return TestClient(app)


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


def _passages(engine: Engine, session: str) -> int:
    with Session(engine) as db:
        return (
            db.scalar(
                select(func.count())
                .select_from(EvidenceRow)
                .where(EvidenceRow.session_id == UUID(session))
            )
            or 0
        )


def test_markdown_upload_becomes_session_passages(
    migrated_engine: Engine, tmp_path: Path
) -> None:
    client = _client(migrated_engine, tmp_path)
    session = client.post("/v1/sessions", headers=HEADERS).json()["id"]

    response = _upload(
        client, session, b"# Notes\n\nRevenue rose 12 percent in 2025.\n", "notes.md"
    )

    assert response.status_code == 201
    assert _passages(migrated_engine, session) >= 1
    with Session(migrated_engine) as db:
        source = db.scalars(
            select(SourceRow).where(SourceRow.session_id == UUID(session))
        ).one()
    assert source.origin == f"upload:{response.json()['sha256']}"


def test_csv_upload_keeps_its_cell_ranges(
    migrated_engine: Engine, tmp_path: Path
) -> None:
    client = _client(migrated_engine, tmp_path)
    session = client.post("/v1/sessions", headers=HEADERS).json()["id"]

    _upload(client, session, b"name,score\nalpha,0.71\nbeta,0.64\n", "scores.csv")

    with Session(migrated_engine) as db:
        kinds = db.scalars(
            select(EvidenceOccurrenceRow.span_kind)
            .join(EvidenceRow, EvidenceRow.id == EvidenceOccurrenceRow.evidence_id)
            .where(EvidenceRow.session_id == UUID(session))
        ).all()
    assert kinds
    assert set(kinds) == {"cells"}


def test_image_upload_is_stored_not_parsed(
    migrated_engine: Engine, tmp_path: Path
) -> None:
    client = _client(migrated_engine, tmp_path)
    session = client.post("/v1/sessions", headers=HEADERS).json()["id"]

    response = _upload(client, session, PNG, "chart.png")

    assert response.status_code == 201
    assert _passages(migrated_engine, session) == 0


def test_unreadable_structured_upload_is_refused_with_422(
    migrated_engine: Engine, tmp_path: Path
) -> None:
    client = _client(migrated_engine, tmp_path)
    session = client.post("/v1/sessions", headers=HEADERS).json()["id"]

    response = _upload(client, session, b"{not json", "broken.json")

    assert response.status_code == 422
    assert _passages(migrated_engine, session) == 0
