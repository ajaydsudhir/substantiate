"""Read routes: an investigation's trace and claims, and one piece of evidence."""

from pathlib import Path
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse

from substantiate.api.investigations import Found
from substantiate.api.read_port import Reads
from substantiate.api.schemas import ClaimOut, EvidenceOut, TraceEventOut
from substantiate.ingestion.page_store import PageStoreError, image_path_for
from substantiate.storage.views import EvidenceView

router = APIRouter(tags=["evidence"])


@router.get("/investigations/{investigation_id}/trace")
def trace(record: Found, reads: Reads) -> list[TraceEventOut]:
    events = reads.trace(record.investigation.id)
    return [TraceEventOut.of(event) for event in events]


@router.get("/investigations/{investigation_id}/claims")
def claims(record: Found, reads: Reads) -> list[ClaimOut]:
    pairs = reads.claims(record.investigation.id)
    return [ClaimOut.of(claim, verdicts) for claim, verdicts in pairs]


@router.get("/evidence/{evidence_id}")
def evidence(evidence_id: UUID, reads: Reads, request: Request) -> EvidenceOut:
    view = reads.evidence(evidence_id)
    if view is None:
        raise HTTPException(status_code=404, detail="evidence not found")
    has_image = _stored_image(request, view) is not None
    return EvidenceOut.of(view, has_image=has_image)


@router.get("/evidence/{evidence_id}/image", response_class=FileResponse)
def evidence_image(evidence_id: UUID, reads: Reads, request: Request) -> FileResponse:
    view = reads.evidence(evidence_id)
    if view is None:
        raise HTTPException(status_code=404, detail="evidence not found")
    path = _stored_image(request, view)
    if path is None:
        raise HTTPException(status_code=404, detail="no image for this evidence")
    return FileResponse(path, media_type="image/png")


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
