"""POST /v1/uploads: one file as the raw request body.

The file name travels in the `X-Filename` header, percent-encoded UTF-8, so no multipart
parser is needed. The type is checked against the bytes (ingestion/sniff.py) before
anything is stored. A file is stored once, under its SHA-256; sending the same bytes
again stores nothing new. The size cap is enforced by the body-size middleware.

Session scope, encryption and purge come with phase 2.3. Until then, uploads are shared
by every key holder, so keep them off on shared servers.
"""

import asyncio
import hashlib
import os
import uuid
from pathlib import Path
from typing import Annotated
from urllib.parse import unquote

from fastapi import APIRouter, Header, HTTPException, Request
from pydantic import BaseModel

from substantiate.ingestion.sniff import UnsupportedUpload, check_upload

router = APIRouter(tags=["uploads"])
MAX_FILENAME_CHARS = 255


class UploadOut(BaseModel):
    sha256: str
    filename: str
    kind: str
    size_bytes: int
    # False when the same bytes were stored before (no second copy is written).
    stored_now: bool


@router.post("/uploads", status_code=201)
async def upload(
    request: Request,
    x_filename: Annotated[str, Header(alias="X-Filename", max_length=2048)],
) -> UploadOut:
    root = request.app.state.upload_dir
    if root is None:
        raise HTTPException(status_code=503, detail="uploads are not configured")
    filename = _clean_filename(x_filename)
    data = await request.body()
    if not data:
        raise HTTPException(status_code=422, detail="the upload is empty")
    try:
        kind = check_upload(filename, data)
    except UnsupportedUpload as error:
        raise HTTPException(status_code=415, detail=str(error)) from error
    digest = hashlib.sha256(data).hexdigest()
    stored_now = await asyncio.to_thread(_store, Path(root), digest, data)
    return UploadOut(
        sha256=digest,
        filename=filename,
        kind=kind,
        size_bytes=len(data),
        stored_now=stored_now,
    )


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


def _store(root: Path, digest: str, data: bytes) -> bool:
    """Write the bytes under their hash. Returns False if they were already there.

    The path comes only from the hash, never from the file name. The write goes to a
    temporary file first, so a reader never sees a partial upload.
    """
    target = root / digest[:2] / digest
    if target.exists():
        return False
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_name(f"{digest}.{uuid.uuid4().hex}.tmp")
    temporary.write_bytes(data)
    os.replace(temporary, target)
    return True
