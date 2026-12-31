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
import re
import uuid
from datetime import datetime
from pathlib import Path
from typing import Annotated
from urllib.parse import unquote
from uuid import UUID

from fastapi import APIRouter, Header, HTTPException, Request
from fastapi.responses import Response
from pydantic import BaseModel
from sqlalchemy import Engine, text
from sqlalchemy.orm import Session

from substantiate.api.deps import Now
from substantiate.api.investigations import SESSION_HEADER
from substantiate.domain.enums import SourceType
from substantiate.domain.evidence import Source
from substantiate.ingestion.blob_cipher import BlobError, open_sealed, seal
from substantiate.ingestion.embedding import Embedder
from substantiate.ingestion.page_store import PageStore
from substantiate.ingestion.parsers.base import ParseError
from substantiate.ingestion.parsers.pdf_document import ingest_pdf
from substantiate.ingestion.parsers.registry import NoParser, ParserRegistry
from substantiate.ingestion.pipeline import ingest_elements
from substantiate.ingestion.sniff import UnsupportedUpload, check_upload
from substantiate.storage.orm import SessionUploadRow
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
    embedder = request.app.state.upload_embedder
    if embedder is not None:
        try:
            await asyncio.to_thread(
                _ingest_by_kind,
                engine,
                request.app.state.page_store,
                request.app.state.upload_parsers,
                embedder,
                session_id=session_id,
                digest=digest,
                data=data,
                filename=filename,
                kind=kind,
            )
        except ParseError as error:
            raise HTTPException(
                status_code=422, detail="this file could not be read"
            ) from error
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


_SESSION_UPLOAD_LOCK = text("SELECT pg_advisory_xact_lock(hashtext(:key))")


def _ingest_by_kind(
    engine: Engine,
    store: PageStore,
    parsers: ParserRegistry | None,
    embedder: Embedder,
    *,
    session_id: UUID,
    digest: str,
    data: bytes,
    filename: str,
    kind: str,
) -> bool:
    """Parse the upload into the session. Returns False when no parser handles it."""
    if kind == "pdf":
        ingest_upload_pdf(
            engine, store, embedder, session_id=session_id, digest=digest, data=data
        )
        return True
    if parsers is None:
        return False
    try:
        elements = parsers.parse(kind, data, filename)
    except NoParser:
        return False
    source = Source(
        id=uuid.uuid5(uuid.NAMESPACE_URL, f"substantiate-upload:{session_id}:{digest}"),
        source_type=SourceType.OTHER,
        origin=f"upload:{digest}",
        snapshot_sha256=digest,
    )
    with Session(engine) as db:
        db.execute(_SESSION_UPLOAD_LOCK, {"key": f"{session_id}:{digest}"})
        ingest_elements(
            db,
            source=source,
            elements=elements,
            extraction_method=f"upload-{kind}",
            embedder=embedder,
            session_id=session_id,
        )
        db.commit()
    return True


def ingest_upload_pdf(
    engine: Engine,
    store: PageStore,
    embedder: Embedder,
    *,
    session_id: UUID,
    digest: str,
    data: bytes,
) -> None:
    """Parse one PDF upload into the session's own passages and page images.

    The source is the session's copy of the file: its lineage key carries the session,
    so another session's upload of the same bytes is a separate source. The lock is
    per session and file, so a repeated upload does not race itself.
    """
    # The id is derived from the session and the hash, so a repeated upload names the
    # same source and the same page folder. Its pages are then removed with it.
    source = Source(
        id=uuid.uuid5(uuid.NAMESPACE_URL, f"substantiate-upload:{session_id}:{digest}"),
        source_type=SourceType.OTHER,
        origin=f"upload:{digest}",
        snapshot_sha256=digest,
    )
    with Session(engine) as db:
        db.execute(_SESSION_UPLOAD_LOCK, {"key": f"{session_id}:{digest}"})
        ingest_pdf(
            db,
            source=source,
            body=data,
            store=store,
            embedder=embedder,
            session_id=session_id,
        )
        db.commit()


def open_blob(root: Path, key: bytes, digest: str) -> bytes:
    """The plaintext of a stored upload. Raises BlobError if it was altered."""
    return open_sealed(key, _blob_path(root, digest).read_bytes(), digest)


_DIGEST = re.compile(r"^[0-9a-f]{64}$")


@router.get("/uploads/{sha256}/document")
def upload_document(
    sha256: str,
    request: Request,
    session_id: Annotated[UUID, Header(alias=SESSION_HEADER)],
) -> Response:
    """The session's own PDF upload, decrypted, for the PDF viewer. Another session
    gets 404 (its upload row is not its own). The bytes are never rendered on this
    origin: attachment, nosniff, and a sandbox policy for any document that opens."""
    root = request.app.state.upload_dir
    key = request.app.state.upload_key
    engine = request.app.state.engine
    if root is None or key is None or engine is None or not _DIGEST.match(sha256):
        raise HTTPException(status_code=404, detail="document not found")
    with Session(engine) as db:
        row = db.get(SessionUploadRow, (session_id, sha256))
        if row is None or row.kind != "pdf":
            raise HTTPException(status_code=404, detail="document not found")
    try:
        data = open_blob(Path(root), key, sha256)
    except (BlobError, OSError) as error:
        raise HTTPException(status_code=404, detail="document not found") from error
    return Response(
        content=data,
        media_type="application/pdf",
        headers={
            "Content-Disposition": 'attachment; filename="document.pdf"',
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "sandbox",
            "Cache-Control": "no-store",
        },
    )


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
