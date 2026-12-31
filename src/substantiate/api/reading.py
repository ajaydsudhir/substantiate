"""Read routes: an investigation's trace and claims, and one piece of evidence."""

import hashlib
from pathlib import Path
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Header, HTTPException, Request
from fastapi.responses import FileResponse, Response

from substantiate.api.investigations import SESSION_HEADER, Found
from substantiate.api.read_port import Reads
from substantiate.api.schemas import ClaimOut, EvidenceOut, TraceEventOut
from substantiate.ingestion.page_store import PageStoreError, image_path_for
from substantiate.storage.views import EvidenceView

router = APIRouter(tags=["evidence"])

# The caller's session. Without it only global passages are visible.
CallerSession = Annotated[UUID | None, Header(alias=SESSION_HEADER)]


def _visible_evidence(
    reads: Reads, evidence_id: UUID, session_id: UUID | None
) -> EvidenceView:
    """The evidence if the caller may see it. Another session's upload gets the same
    404 as a missing id, so ids cannot be probed."""
    view = reads.evidence(evidence_id)
    if view is None or view.session_id not in (None, session_id):
        raise HTTPException(status_code=404, detail="evidence not found")
    return view


@router.get("/investigations/{investigation_id}/trace")
def trace(record: Found, reads: Reads) -> list[TraceEventOut]:
    events = reads.trace(record.investigation.id)
    return [TraceEventOut.of(event) for event in events]


@router.get("/investigations/{investigation_id}/claims")
def claims(record: Found, reads: Reads) -> list[ClaimOut]:
    pairs = reads.claims(record.investigation.id)
    return [ClaimOut.of(claim, verdicts) for claim, verdicts in pairs]


@router.get("/evidence/{evidence_id}")
def evidence(
    evidence_id: UUID, reads: Reads, request: Request, session_id: CallerSession = None
) -> EvidenceOut:
    view = _visible_evidence(reads, evidence_id, session_id)
    has_image = _stored_image(request, view) is not None
    has_snapshot = _stored_snapshot(request, view) is not None
    return EvidenceOut.of(view, has_image=has_image, has_snapshot=has_snapshot)


@router.get("/evidence/{evidence_id}/image", response_class=FileResponse)
def evidence_image(
    evidence_id: UUID, reads: Reads, request: Request, session_id: CallerSession = None
) -> FileResponse:
    view = _visible_evidence(reads, evidence_id, session_id)
    path = _stored_image(request, view)
    if path is None:
        raise HTTPException(status_code=404, detail="no image for this evidence")
    return FileResponse(path, media_type="image/png")


@router.get("/evidence/{evidence_id}/snapshot")
def evidence_snapshot(
    evidence_id: UUID, reads: Reads, request: Request, session_id: CallerSession = None
) -> Response:
    """The fetched page of this evidence's source, as plain bytes. It is served as
    text/plain or as an attachment, never rendered on this origin, and its hash is
    checked first: a file changed on disk is refused, not served."""
    view = _visible_evidence(reads, evidence_id, session_id)
    path = _stored_snapshot(request, view)
    recorded = view.source.snapshot_sha256
    if path is None or recorded is None:
        raise HTTPException(status_code=404, detail="no snapshot for this evidence")
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != recorded:
        raise HTTPException(
            status_code=409, detail="snapshot does not match its recorded hash"
        )
    is_pdf = path.suffix == ".pdf"
    return Response(
        content=data,
        media_type="application/pdf" if is_pdf else "text/plain; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="snapshot{path.suffix}"',
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "sandbox",
        },
    )


def _stored_snapshot(request: Request, view: EvidenceView) -> Path | None:
    """Path of the source's stored snapshot, or None if absent or unsafe."""
    store = request.app.state.page_store
    if store is None or view.source.snapshot_sha256 is None:
        return None
    try:
        return store.find_snapshot(view.source.id)
    except PageStoreError:
        return None


def _stored_image(request: Request, view: EvidenceView) -> Path | None:
    """Absolute path of the evidence image, or None if absent or unsafe."""
    store = request.app.state.page_store
    if store is None:
        return None
    relative = image_path_for(view.evidence.source_id, view.evidence.location)
    if relative is None:
        return None
    try:
        return store.resolve(relative)
    except PageStoreError, FileNotFoundError:
        return None
