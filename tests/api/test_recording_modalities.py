"""Each evidence modality is recorded with its span and replays with it (task 12.4).
No database, no model: a fake read port stands in for the stored run."""

import json
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import pytest

from substantiate.api import recording
from substantiate.api.replay import ReplayStore
from substantiate.domain.claims import Claim, EvidenceRelationship
from substantiate.domain.enums import (
    Modality,
    RelationshipType,
    SourceType,
    VerificationMethod,
    VerificationStatus,
)
from substantiate.domain.evidence import Evidence, Location, content_hash
from substantiate.domain.investigation import Investigation, InvestigationRecord
from substantiate.domain.spans import (
    BoundingBox,
    CellSpan,
    CharSpan,
    LineSpan,
    PageBBoxSpan,
    Span,
    TimeSpan,
)
from substantiate.storage.views import EvidenceView, SourceView

NOW = datetime(2026, 12, 31, 9, 0, tzinfo=UTC)

# The span each modality is stored with, or None where the pipeline writes none.
SPAN_FOR: dict[Modality, Span | None] = {
    Modality.TEXT: CharSpan(start=0, end=12),
    Modality.TABLE: CellSpan(ref="B2"),
    Modality.FIGURE: PageBBoxSpan(page=2, bbox=BoundingBox(x0=1, y0=1, x1=50, y1=40)),
    Modality.CHART: PageBBoxSpan(page=2, bbox=BoundingBox(x0=1, y0=1, x1=50, y1=40)),
    Modality.DIAGRAM: PageBBoxSpan(page=2, bbox=BoundingBox(x0=1, y0=1, x1=50, y1=40)),
    Modality.IMAGE: PageBBoxSpan(page=2, bbox=BoundingBox(x0=1, y0=1, x1=50, y1=40)),
    Modality.CODE: LineSpan(start=3, end=5),
    Modality.SPREADSHEET_RANGE: CellSpan(ref="A1:C2"),
    Modality.STRUCTURED_RECORD: LineSpan(start=1, end=1),
    Modality.TRANSCRIPT: TimeSpan(start=0.0, end=4.5),
    Modality.AUDIO: TimeSpan(start=0.0, end=4.5),
    Modality.VIDEO: TimeSpan(start=0.0, end=4.5),
    Modality.FILING_FACT: None,
    Modality.EMAIL: None,
    Modality.HEALTH_RECORD: None,
}


class _Port:
    """The read port's four reads, over one stored investigation."""

    def __init__(self, record: InvestigationRecord, pairs: list, views: dict) -> None:
        self._record = record
        self._pairs = pairs
        self._views = views

    def record(self, investigation_id: UUID) -> InvestigationRecord | None:
        return self._record

    def claims(self, investigation_id: UUID) -> list[Any]:
        return self._pairs

    def evidence(self, evidence_id: UUID) -> EvidenceView | None:
        return self._views.get(evidence_id)

    def trace(self, investigation_id: UUID) -> list[Any]:
        return []

    def pending_state(self, investigation_id: UUID) -> None:
        return None


def _stored(modality: Modality, query: str) -> tuple[_Port, Investigation]:
    investigation = Investigation(
        id=uuid4(), session_id=uuid4(), query=query, created_at=NOW
    )
    text = f"{modality.value} passage"
    evidence = Evidence(
        id=uuid4(),
        source_id=uuid4(),
        content=text,
        modality=modality,
        location=Location(page=2),
        extraction_method="test",
        content_hash=content_hash(text),
    )
    claim = Claim(
        id=uuid4(),
        investigation_id=investigation.id,
        text=f"A {modality.value} claim.",
        claim_type="fact",
    )
    relationship = EvidenceRelationship(
        claim_id=claim.id,
        evidence_id=evidence.id,
        relationship_type=RelationshipType.SUPPORTS,
        explanation="The passage says so.",
        verification_method=VerificationMethod.MODEL,
        verification_status=VerificationStatus.SUPPORTED,
        verifier_model="test-model",
        prompt_version="test-v1",
        span=SPAN_FOR[modality],
    )
    view = EvidenceView(
        evidence=evidence,
        source=SourceView(
            id=evidence.source_id,
            origin=f"https://example.org/{modality.value}",
            source_type=SourceType.OFFICIAL_REPORT.value,
            publisher=None,
            published_on=None,
            credibility_tier=None,
            credibility_rationale=None,
        ),
        span=SPAN_FOR[modality],
    )
    record = InvestigationRecord(investigation=investigation)
    port = _Port(record, [(claim, [relationship])], {evidence.id: view})
    return port, investigation


@pytest.mark.parametrize("modality", list(Modality), ids=lambda m: m.value)
def test_each_modality_records_and_replays_with_its_span(
    modality: Modality, tmp_path: Path
) -> None:
    port, investigation = _stored(modality, f"question about {modality.value}")

    snapshot = recording.write_recording(port, investigation.id)
    path = tmp_path / f"{modality.value}.json"
    recording.save(snapshot, path)
    replay = ReplayStore([recording.load(path)])

    [item] = snapshot.evidence
    view = replay.evidence_view(item.evidence.id)
    assert view is not None
    assert view.evidence.modality is modality
    assert view.span == SPAN_FOR[modality]


def test_a_recording_without_a_span_field_still_loads(tmp_path: Path) -> None:
    """Recordings made before spans were recorded have no `span` key: they load with
    span None, so the format version does not change."""
    port, investigation = _stored(Modality.TABLE, "an old recording")
    snapshot = recording.write_recording(port, investigation.id)
    path = tmp_path / "old.json"
    recording.save(snapshot, path)
    data = json.loads(path.read_text(encoding="utf-8"))
    for item in data["evidence"]:
        del item["span"]
    path.write_text(json.dumps(data), encoding="utf-8")

    loaded = recording.load(path)

    assert loaded.format_version == 1
    assert loaded.evidence[0].span is None


def test_a_session_upload_is_refused_by_the_recorder() -> None:
    """Recording copies evidence into a public file, so an upload must not reach it."""
    port, investigation = _stored(Modality.TEXT, "question about uploads")
    (view,) = port._views.values()
    upload = replace(view.source, session_id=uuid4())
    port._views = {key: replace(view, source=upload) for key in port._views}

    with pytest.raises(ValueError, match="session upload"):
        recording.write_recording(port, investigation.id)
