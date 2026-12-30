"""POST /v1/uploads: type check, size cap, one stored copy per content hash."""

import hashlib
from pathlib import Path
from typing import Any
from urllib.parse import quote

from fastapi.testclient import TestClient

from substantiate.api.app import create_app

API_KEY = "a" * 40
HEADERS = {"X-API-Key": API_KEY}
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 16


def _client(upload_dir: Path | None, max_upload_bytes: int = 1000) -> TestClient:
    app = create_app(
        api_keys=frozenset({API_KEY}),
        upload_dir=upload_dir,
        max_upload_bytes=max_upload_bytes,
    )
    return TestClient(app)


def _post(client: TestClient, data: bytes, filename: str) -> Any:
    return client.post(
        "/v1/uploads",
        headers={
            **HEADERS,
            "X-Filename": quote(filename),
            "Content-Type": "application/octet-stream",
        },
        content=data,
    )


def _files(root: Path) -> list[Path]:
    return sorted(path for path in root.rglob("*") if path.is_file())


def test_a_matching_upload_is_stored_under_its_hash(tmp_path: Path) -> None:
    data = b"hello, evidence\n"
    with _client(tmp_path / "uploads") as client:
        response = _post(client, data, "notes.txt")

    assert response.status_code == 201
    body = response.json()
    digest = hashlib.sha256(data).hexdigest()
    assert body == {
        "sha256": digest,
        "filename": "notes.txt",
        "kind": "text",
        "size_bytes": len(data),
        "stored_now": True,
    }
    stored = tmp_path / "uploads" / digest[:2] / digest
    assert stored.read_bytes() == data


def test_the_same_bytes_are_stored_once(tmp_path: Path) -> None:
    data = b"same bytes\n"
    with _client(tmp_path / "uploads") as client:
        first = _post(client, data, "a.txt").json()
        second = _post(client, data, "copy-of-a.txt")

    assert second.status_code == 201
    assert second.json()["stored_now"] is False
    assert second.json()["sha256"] == first["sha256"]
    assert len(_files(tmp_path / "uploads")) == 1


def test_a_declared_type_that_does_not_match_is_415(tmp_path: Path) -> None:
    with _client(tmp_path / "uploads") as client:
        response = _post(client, PNG, "paper.pdf")

    assert response.status_code == 415
    assert "declared pdf, found png" in response.text
    assert _files(tmp_path / "uploads") == []


def test_an_unknown_file_type_is_415(tmp_path: Path) -> None:
    with _client(tmp_path / "uploads") as client:
        response = _post(client, b"MZ\x90\x00" + b"\x00" * 8, "tool.exe")

    assert response.status_code == 415


def test_an_upload_over_the_size_cap_is_413_and_nothing_is_stored(
    tmp_path: Path,
) -> None:
    with _client(tmp_path / "uploads", max_upload_bytes=1000) as client:
        response = _post(client, b"x" * 1001, "big.txt")

    assert response.status_code == 413
    assert _files(tmp_path / "uploads") == []


def test_an_upload_at_the_size_cap_is_accepted(tmp_path: Path) -> None:
    with _client(tmp_path / "uploads", max_upload_bytes=1000) as client:
        response = _post(client, b"x" * 1000, "edge.txt")

    assert response.status_code == 201


def test_an_empty_upload_is_422(tmp_path: Path) -> None:
    with _client(tmp_path / "uploads") as client:
        response = _post(client, b"", "empty.txt")

    assert response.status_code == 422


def test_a_filename_with_a_path_is_422_and_nothing_is_stored(tmp_path: Path) -> None:
    with _client(tmp_path / "uploads") as client:
        response = _post(client, b"text\n", "../../etc/notes.txt")

    assert response.status_code == 422
    assert _files(tmp_path / "uploads") == []


def test_a_non_ascii_filename_is_kept_as_sent(tmp_path: Path) -> None:
    with _client(tmp_path / "uploads") as client:
        response = _post(client, b"text\n", "résumé.txt")

    assert response.json()["filename"] == "résumé.txt"


def test_uploads_are_off_without_an_upload_directory() -> None:
    with _client(None) as client:
        response = _post(client, b"text\n", "notes.txt")

    assert response.status_code == 503


def test_an_upload_needs_the_api_key(tmp_path: Path) -> None:
    with _client(tmp_path / "uploads") as client:
        response = client.post(
            "/v1/uploads",
            headers={"X-Filename": "notes.txt"},
            content=b"text\n",
        )

    assert response.status_code == 401
