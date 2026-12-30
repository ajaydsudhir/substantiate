"""Uploads: one file per request, attached to a session, encrypted at rest.

POST /v1/uploads takes the raw file as the body and the name in `X-Filename` (percent-
encoded UTF-8), so no multipart parser is needed. The session comes from `X-Session-ID`.
The type is checked against the bytes (ingestion/sniff.py) before anything is stored.

Storage: one encrypted blob per content hash under `upload_dir`, plus one row per
(session, hash) in the database. A session's rows go at close or expiry; a blob goes
once no session refers to it.

Locking: store and release take the same Postgres advisory lock for a hash, and the
reference check happens under that lock. So a blob is never deleted while an upload is
linking it, in this process or another. The session row lock (`get_session(for_update)`)
keeps an upload from attaching to a session that is closing.
"""

import asyncio
import hashlib
import os
import uuid
from datetime import datetime
from pathlib import Path
from typing import Annotated
from urllib.parse import unquote
from uuid import UUID

from fastapi import APIRouter, Header, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import Engine, text
from sqlalchemy.orm import Session

from substantiate.api.deps import Now
from substantiate.api.investigations import SESSION_HEADER
from substantiate.ingestion.blob_cipher import open_sealed, seal
from substantiate.ingestion.sniff import UnsupportedUpload, check_upload
from substantiate.storage.session_repository import SessionRepository

router = APIRouter(tags=["uploads"])
MAX_FILENAME_CHARS = 255
_LOCK = text("SELECT pg_advisory_xact_lock(hashtext(:sha))")
_REFERENCED = text("SELECT 1 FROM session.session_uploads WHERE sha256 = :sha LIMIT 1")


class UploadOut(BaseModel):
    sha256: str
    filename: str
    kind: str
    size_bytes: int
    # False when these bytes were already stored; no second copy is written.
    stored_now: bool


class UploadRefused(Exception):
    """The session does not exist, or it is closed."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


@router.post("/uploads", status_code=201)
async def upload(
    request: Request,
    session_id: Annotated[UUID, Header(alias=SESSION_HEADER)],
    x_filename: Annotated[str, Header(alias="X-Filename", max_length=2048)],
    now: Now,
) -> UploadOut:
    root = request.app.state.upload_dir
    key = request.app.state.upload_key
    engine = request.app.state.engine
    if root is None or key is None or engine is None:
        raise HTTPException(
            status_code=503,
            detail=(
                "uploads are not configured: set UPLOAD_DIR and SUBSTANTIATE_DATA_KEY"
            ),
        )
    filename = _clean_filename(x_filename)
    data = await request.body()
    if not data:
        raise HTTPException(status_code=422, detail="the upload is empty")
    try:
        kind = check_upload(filename, data)
    except UnsupportedUpload as error:
        raise HTTPException(status_code=415, detail=str(error)) from error
    digest = hashlib.sha256(data).hexdigest()
    try:
        stored_now = await asyncio.to_thread(
            store_upload,
            engine,
            Path(root),
            key,
            session_id=session_id,
            digest=digest,
            data=data,
            filename=filename,
            kind=kind,
            now=now,
        )
    except UploadRefused as error:
        if error.reason == "closed":
            raise HTTPException(status_code=409, detail="session is closed") from error
        raise HTTPException(status_code=404, detail="session not found") from error
    return UploadOut(
        sha256=digest,
        filename=filename,
        kind=kind,
        size_bytes=len(data),
        stored_now=stored_now,
    )


def store_upload(
    engine: Engine,
    root: Path,
    key: bytes,
    *,
    session_id: UUID,
    digest: str,
    data: bytes,
    filename: str,
    kind: str,
    now: datetime,
) -> bool:
    """Write the sealed blob if the hash is new, and attach it to the session.
    Returns True when a blob was written now."""
    with Session(engine) as db:
        repo = SessionRepository(db)
        session_row = repo.get_session(session_id, for_update=True)
        if session_row is None:
            raise UploadRefused("unknown")
        if session_row.closed_at is not None:
            raise UploadRefused("closed")
        db.execute(_LOCK, {"sha": digest})
        stored_now = _write_blob_if_missing(root, key, digest, data)
        repo.link_upload(
            session_id,
            digest,
            filename=filename,
            kind=kind,
            size_bytes=len(data),
            now=now,
        )
        db.commit()
    return stored_now


def release_session_uploads(engine: Engine, root: Path, session_id: UUID) -> int:
    """Remove a session's upload references, then delete each blob no session uses.
    Called after the session is closed or expired. Returns the blobs deleted."""
    with Session(engine) as db:
        candidates = SessionRepository(db).unlink_session_uploads(session_id)
        db.commit()
    deleted = 0
    for digest in candidates:
        with engine.begin() as conn:
            conn.execute(_LOCK, {"sha": digest})
            if conn.execute(_REFERENCED, {"sha": digest}).first() is None:
                path = _blob_path(root, digest)
                if path.exists():
                    path.unlink()
                    deleted += 1
    return deleted


def open_blob(root: Path, key: bytes, digest: str) -> bytes:
    """The plaintext of a stored upload. Raises BlobError if it was altered."""
    return open_sealed(key, _blob_path(root, digest).read_bytes(), digest)


def _blob_path(root: Path, digest: str) -> Path:
    # The path comes only from a hash, never from a file name.
    return root / digest[:2] / digest


def _write_blob_if_missing(root: Path, key: bytes, digest: str, data: bytes) -> bool:
    target = _blob_path(root, digest)
    if target.exists():
        return False
    target.parent.mkdir(parents=True, exist_ok=True)
    # Written to a temporary name first, so a reader never sees a partial blob.
    temporary = target.with_name(f"{digest}.{uuid.uuid4().hex}.tmp")
    temporary.write_bytes(seal(key, data, digest))
    os.replace(temporary, target)
    return True


def _clean_filename(raw: str) -> str:
    """The name as the user sent it, for display only. It is never used as a path."""
    name = unquote(raw)
    if not name.strip() or len(name) > MAX_FILENAME_CHARS:
        raise HTTPException(status_code=422, detail="filename is missing or too long")
    if "/" in name or "\\" in name:
        raise HTTPException(
            status_code=422, detail="filename must not contain path separators"
        )
    if any(ord(char) < 32 or ord(char) == 127 for char in name):
        raise HTTPException(status_code=422, detail="filename has control characters")
    return name
