"""Purge: a session's upload rows and blobs go at close or expiry, and a blob another
session still uses stays."""

from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.parse import quote

from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

from substantiate.api.app import create_app
from substantiate.api.expiry import expire_sessions
from substantiate.api.uploads import open_blob, release_session_uploads

API_KEY = "a" * 40
HEADERS = {"X-API-Key": API_KEY}
KEY = bytes(range(32))
DATA = b"account statement, sensitive\n"


def _client(engine: Engine, root: Path) -> TestClient:
    app = create_app(
        engine,
        api_keys=frozenset({API_KEY}),
        upload_dir=root,
        upload_key=KEY,
    )
    return TestClient(app)


def _session(client: TestClient) -> str:
    return client.post("/v1/sessions", headers=HEADERS).json()["id"]


def _upload(client: TestClient, session: str, data: bytes = DATA) -> str:
    response = client.post(
        "/v1/uploads",
        headers={
            **HEADERS,
            "X-Session-ID": session,
            "X-Filename": quote("statement.txt"),
        },
        content=data,
    )
    assert response.status_code == 201, response.text
    digest: str = response.json()["sha256"]
    return digest


def _rows(engine: Engine, session: str) -> int:
    with engine.connect() as conn:
        return int(
            conn.execute(
                text(
                    "select count(*) from session.session_uploads "
                    "where session_id = cast(:sid as uuid)"
                ),
                {"sid": session},
            ).scalar_one()
        )


def test_the_blob_and_its_row_are_gone_at_close(
    migrated_engine: Engine, tmp_path: Path
) -> None:
    root = tmp_path / "uploads"
    with _client(migrated_engine, root) as client:
        session = _session(client)
        digest = _upload(client, session)
        assert (root / digest[:2] / digest).is_file()
        assert _rows(migrated_engine, session) == 1

        response = client.delete(f"/v1/sessions/{session}", headers=HEADERS)

    assert response.status_code == 200
    assert _rows(migrated_engine, session) == 0
    assert not (root / digest[:2] / digest).exists()


def test_a_blob_shared_with_another_session_stays_until_that_one_closes(
    migrated_engine: Engine, tmp_path: Path
) -> None:
    root = tmp_path / "uploads"
    with _client(migrated_engine, root) as client:
        first = _session(client)
        second = _session(client)
        digest = _upload(client, first)
        assert _upload(client, second) == digest

        client.delete(f"/v1/sessions/{first}", headers=HEADERS)
        assert (root / digest[:2] / digest).is_file()
        assert open_blob(root, KEY, digest) == DATA
        assert _rows(migrated_engine, second) == 1

        client.delete(f"/v1/sessions/{second}", headers=HEADERS)
        assert not (root / digest[:2] / digest).exists()


def test_expiry_releases_uploads_of_the_sessions_it_closes(
    migrated_engine: Engine, tmp_path: Path
) -> None:
    root = tmp_path / "uploads"
    with _client(migrated_engine, root) as client:
        session = _session(client)
        digest = _upload(client, session)

    # A later clock: the session was last seen before the cutoff, so it expires.
    closed = expire_sessions(
        migrated_engine,
        ttl=timedelta(hours=1),
        now=datetime.now(UTC) + timedelta(days=2),
        on_closed=lambda sid, _sources: release_session_uploads(
            migrated_engine, root, sid
        ),
    )

    assert closed == 1
    assert _rows(migrated_engine, session) == 0
    assert not (root / digest[:2] / digest).exists()
