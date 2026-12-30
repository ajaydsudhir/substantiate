"""POST /v1/uploads: session scope, type check, size cap, encrypted once per hash."""

import hashlib
from pathlib import Path
from typing import Any
from urllib.parse import quote

from fastapi.testclient import TestClient
from sqlalchemy import Engine

from substantiate.api.app import create_app
from substantiate.api.uploads import open_blob

API_KEY = "a" * 40
HEADERS = {"X-API-Key": API_KEY}
KEY = bytes(range(32))
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 16


def _client(
    engine: Engine,
    upload_dir: Path | None,
    *,
    key: bytes | None = KEY,
    max_upload_bytes: int = 1000,
) -> TestClient:
    app = create_app(
        engine,
        api_keys=frozenset({API_KEY}),
        upload_dir=upload_dir,
        upload_key=key,
        max_upload_bytes=max_upload_bytes,
    )
    return TestClient(app)


def _session(client: TestClient) -> str:
    return client.post("/v1/sessions", headers=HEADERS).json()["id"]


def _post(client: TestClient, data: bytes, filename: str, session: str) -> Any:
    return client.post(
        "/v1/uploads",
        headers={
            **HEADERS,
            "X-Session-ID": session,
            "X-Filename": quote(filename),
            "Content-Type": "application/octet-stream",
        },
        content=data,
    )


def _files(root: Path) -> list[Path]:
    return sorted(path for path in root.rglob("*") if path.is_file())


def test_a_matching_upload_is_stored_encrypted_under_its_hash(
    migrated_engine: Engine, tmp_path: Path
) -> None:
    data = b"hello, evidence\n"
    root = tmp_path / "uploads"
    with _client(migrated_engine, root) as client:
        response = _post(client, data, "notes.txt", _session(client))

    assert response.status_code == 201
    digest = hashlib.sha256(data).hexdigest()
    assert response.json() == {
        "sha256": digest,
        "filename": "notes.txt",
        "kind": "text",
        "size_bytes": len(data),
        "stored_now": True,
    }
    assert data not in (root / digest[:2] / digest).read_bytes()
    assert open_blob(root, KEY, digest) == data


def test_the_same_bytes_in_two_sessions_are_stored_once(
    migrated_engine: Engine, tmp_path: Path
) -> None:
    data = b"same bytes\n"
    root = tmp_path / "uploads"
    with _client(migrated_engine, root) as client:
        first = _post(client, data, "a.txt", _session(client))
        second = _post(client, data, "copy-of-a.txt", _session(client))

    assert first.json()["stored_now"] is True
    assert second.status_code == 201
    assert second.json()["stored_now"] is False
    assert second.json()["sha256"] == first.json()["sha256"]
    assert len(_files(root)) == 1


def test_a_declared_type_that_does_not_match_is_415(
    migrated_engine: Engine, tmp_path: Path
) -> None:
    root = tmp_path / "uploads"
    with _client(migrated_engine, root) as client:
        response = _post(client, PNG, "paper.pdf", _session(client))

    assert response.status_code == 415
    assert "declared pdf, found png" in response.text
    assert _files(root) == []


def test_an_unknown_file_type_is_415(migrated_engine: Engine, tmp_path: Path) -> None:
    with _client(migrated_engine, tmp_path / "uploads") as client:
        response = _post(
            client, b"MZ\x90\x00" + b"\x00" * 8, "tool.exe", _session(client)
        )

    assert response.status_code == 415


def test_an_upload_over_the_size_cap_is_413_and_nothing_is_stored(
    migrated_engine: Engine, tmp_path: Path
) -> None:
    root = tmp_path / "uploads"
    with _client(migrated_engine, root, max_upload_bytes=1000) as client:
        response = _post(client, b"x" * 1001, "big.txt", _session(client))

    assert response.status_code == 413
    assert _files(root) == []


def test_an_upload_at_the_size_cap_is_accepted(
    migrated_engine: Engine, tmp_path: Path
) -> None:
    with _client(
        migrated_engine, tmp_path / "uploads", max_upload_bytes=1000
    ) as client:
        response = _post(client, b"x" * 1000, "edge.txt", _session(client))

    assert response.status_code == 201


def test_an_empty_upload_is_422(migrated_engine: Engine, tmp_path: Path) -> None:
    with _client(migrated_engine, tmp_path / "uploads") as client:
        response = _post(client, b"", "empty.txt", _session(client))

    assert response.status_code == 422


def test_a_filename_with_a_path_is_422_and_nothing_is_stored(
    migrated_engine: Engine, tmp_path: Path
) -> None:
    root = tmp_path / "uploads"
    with _client(migrated_engine, root) as client:
        response = _post(client, b"text\n", "../../etc/notes.txt", _session(client))

    assert response.status_code == 422
    assert _files(root) == []


def test_a_non_ascii_filename_is_kept_as_sent(
    migrated_engine: Engine, tmp_path: Path
) -> None:
    with _client(migrated_engine, tmp_path / "uploads") as client:
        response = _post(client, b"text\n", "résumé.txt", _session(client))

    assert response.json()["filename"] == "résumé.txt"


def test_uploads_are_off_without_an_upload_directory(migrated_engine: Engine) -> None:
    with _client(migrated_engine, None) as client:
        response = _post(client, b"text\n", "notes.txt", _session(client))

    assert response.status_code == 503


def test_uploads_are_off_without_the_encryption_key(
    migrated_engine: Engine, tmp_path: Path
) -> None:
    root = tmp_path / "uploads"
    with _client(migrated_engine, root, key=None) as client:
        response = _post(client, b"text\n", "notes.txt", _session(client))

    assert response.status_code == 503
    assert _files(root) == []


def test_an_upload_needs_the_session_header(
    migrated_engine: Engine, tmp_path: Path
) -> None:
    with _client(migrated_engine, tmp_path / "uploads") as client:
        response = client.post(
            "/v1/uploads",
            headers={**HEADERS, "X-Filename": "notes.txt"},
            content=b"text\n",
        )

    assert response.status_code == 422


def test_an_upload_to_an_unknown_session_is_404(
    migrated_engine: Engine, tmp_path: Path
) -> None:
    root = tmp_path / "uploads"
    with _client(migrated_engine, root) as client:
        response = _post(
            client, b"text\n", "notes.txt", "00000000-0000-4000-8000-000000000001"
        )

    assert response.status_code == 404
    assert _files(root) == []


def test_an_upload_to_a_closed_session_is_409(
    migrated_engine: Engine, tmp_path: Path
) -> None:
    root = tmp_path / "uploads"
    with _client(migrated_engine, root) as client:
        session = _session(client)
        client.delete(f"/v1/sessions/{session}", headers=HEADERS)
        response = _post(client, b"text\n", "notes.txt", session)

    assert response.status_code == 409
    assert _files(root) == []


def test_an_upload_needs_the_api_key(migrated_engine: Engine, tmp_path: Path) -> None:
    with _client(migrated_engine, tmp_path / "uploads") as client:
        response = client.post(
            "/v1/uploads",
            headers={"X-Session-ID": _session(client), "X-Filename": "notes.txt"},
            content=b"text\n",
        )

    assert response.status_code == 401
