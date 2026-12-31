"""Recorded investigations for read-only replay (step 266).

One JSON file holds one finished investigation: its record, claims with their verdicts,
trace, and every evidence row a verdict cites, with its source. `write_recording` reads
them through the same read port the routes use, so a recording holds exactly what the
API would have returned. Format version 1.
"""

from dataclasses import asdict
from datetime import date
from pathlib import Path
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from substantiate.api.read_port import ReadPort
from substantiate.domain.claims import Claim, EvidenceRelationship
from substantiate.domain.evidence import Evidence
from substantiate.domain.investigation import InvestigationRecord, TraceEvent
from substantiate.domain.spans import Span
from substantiate.ingestion.page_store import PageStore, PageStoreError, image_path_for
from substantiate.storage.views import EvidenceView, SourceView

FORMAT_VERSION = 1


class _Strict(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class RecordedSource(_Strict):
    id: UUID
    origin: str
    source_type: str
    publisher: str | None
    published_on: date | None
    credibility_tier: str | None
    credibility_rationale: str | None


class RecordedEvidence(_Strict):
    evidence: Evidence
    source: RecordedSource
    # Optional: recordings made before spans were recorded load with None.
    span: Span | None = None


class RecordedClaim(_Strict):
    claim: Claim
    relationships: list[EvidenceRelationship]


class RecordedInvestigation(_Strict):
    format_version: Literal[1]
    record: InvestigationRecord
    claims: list[RecordedClaim]
    trace: list[TraceEvent]
    evidence: list[RecordedEvidence]

    def view_of(self, item: RecordedEvidence) -> EvidenceView:
        source = item.source
        return EvidenceView(
            evidence=item.evidence,
            source=SourceView(
                id=source.id,
                origin=source.origin,
                source_type=source.source_type,
                publisher=source.publisher,
                published_on=source.published_on,
                credibility_tier=source.credibility_tier,
                credibility_rationale=source.credibility_rationale,
            ),
            span=item.span,
        )


def save(recording: RecordedInvestigation, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        recording.model_dump_json(indent=2) + "\n",
        encoding="utf-8",
    )


def load(path: Path) -> RecordedInvestigation:
    return RecordedInvestigation.model_validate_json(path.read_text(encoding="utf-8"))


def write_recording(port: ReadPort, investigation_id: UUID) -> RecordedInvestigation:
    """Snapshot a finished investigation through the read port. Raises LookupError
    if the investigation is missing or the evidence a verdict cites is missing."""
    record = port.record(investigation_id)
    if record is None:
        raise LookupError(f"investigation {investigation_id} not found")
    pairs = port.claims(investigation_id)
    cited: dict[UUID, RecordedEvidence] = {}
    for _, relationships in pairs:
        for relationship in relationships:
            if relationship.evidence_id in cited:
                continue
            view = port.evidence(relationship.evidence_id)
            if view is None:
                raise LookupError(f"evidence {relationship.evidence_id} not found")
            # Snapshots are not part of the recording format; replay serves no snapshot.
            source_fields = asdict(view.source)
            source_fields.pop("snapshot_sha256")
            # A recording is public replay. A session's upload is private and is purged
            # at close, so it is refused here rather than copied into a file.
            if source_fields.pop("session_id") is not None:
                raise ValueError("a session upload cannot be recorded")
            cited[relationship.evidence_id] = RecordedEvidence(
                evidence=view.evidence,
                source=RecordedSource(**source_fields),
                span=view.span,
            )
    return RecordedInvestigation(
        format_version=FORMAT_VERSION,
        record=record,
        claims=[
            RecordedClaim(claim=claim, relationships=relationships)
            for claim, relationships in pairs
        ],
        trace=port.trace(investigation_id),
        evidence=list(cited.values()),
    )


def copy_page_images(
    recording: RecordedInvestigation, source: PageStore, target: PageStore
) -> int:
    """Copy the page image of each cited piece of evidence that has one. Returns the
    number copied. Evidence with no stored image is skipped, as the API shows it.
    """
    copied = 0
    for item in recording.evidence:
        relative = image_path_for(item.evidence.source_id, item.evidence.location)
        if relative is None:
            continue
        try:
            path = source.resolve(relative)
        except PageStoreError, FileNotFoundError:
            continue
        destination = target.root / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(path.read_bytes())
        copied += 1
    return copied
