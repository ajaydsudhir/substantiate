"""Shared fixtures for the API tests: one seeded investigation with evidence."""

from datetime import UTC, date, datetime
from decimal import Decimal
from uuid import UUID, uuid4

import pytest
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from substantiate.domain.claims import Claim, EvidenceRelationship
from substantiate.domain.enums import (
    Modality,
    RelationshipType,
    SourceType,
    VerificationMethod,
    VerificationStatus,
)
from substantiate.domain.evidence import (
    BoundingBox,
    Evidence,
    Location,
    Source,
    content_hash,
)
from substantiate.domain.investigation import Investigation, Stage, TraceEvent
from substantiate.storage.repositories import EvidenceRepository, SourceRepository
from substantiate.storage.session_repository import SessionRepository

NOW = datetime(2026, 12, 23, 12, 0, tzinfo=UTC)
PASSAGE = "Tool X returns JSON when asked."


@pytest.fixture
def seeded(migrated_engine: Engine) -> dict[str, UUID]:
    return seed_investigation(migrated_engine)


def seed_investigation(migrated_engine: Engine) -> dict[str, UUID]:
    ids = {
        "session": uuid4(),
        "investigation": uuid4(),
        "claim": uuid4(),
        "evidence": uuid4(),
    }
    source = Source(
        id=uuid4(),
        source_type=SourceType.PEER_REVIEWED_PAPER,
        origin="doi:10.1000/tool-x",
        published_on=date(2025, 3, 1),
    )
    evidence = Evidence(
        id=ids["evidence"],
        source_id=source.id,
        content=PASSAGE,
        modality=Modality.TEXT,
        location=Location(page=3, section="Results"),
        bbox=BoundingBox(x0=1, y0=2, x1=30, y1=4),
        extraction_method="docling",
        content_hash=content_hash(PASSAGE),
    )
    investigation = Investigation(
        id=ids["investigation"],
        session_id=ids["session"],
        query="does tool X support JSON?",
        created_at=NOW,
    )
    claim = Claim(
        id=ids["claim"],
        investigation_id=ids["investigation"],
        text="Tool X supports JSON output.",
        claim_type="capability",
    )
    verdict = EvidenceRelationship(
        claim_id=ids["claim"],
        evidence_id=ids["evidence"],
        relationship_type=RelationshipType.SUPPORTS,
        explanation="The passage states it directly.",
        verification_method=VerificationMethod.MODEL,
        verification_status=VerificationStatus.SUPPORTED,
        verifier_model="claude-haiku-5-5",
        prompt_version="verify-v1",
    )
    events = [
        TraceEvent(
            id=uuid4(),
            investigation_id=ids["investigation"],
            sequence=sequence,
            stage=stage,
            decision={"note": note},
            cost_usd=Decimal("0.01"),
        )
        for sequence, (stage, note) in enumerate(
            [(Stage.PLAN, "two claims"), (Stage.ANSWER, "strong")]
        )
    ]
    with Session(migrated_engine) as db:
        SourceRepository(db).get_or_add(source)
        EvidenceRepository(db).get_or_add(evidence)
        repo = SessionRepository(db)
        repo.open_session(ids["session"], NOW)
        repo.add_investigation(investigation)
        repo.add_claim(claim)
        repo.add_relationship(verdict)
        for event in reversed(events):
            repo.add_trace_event(event)
        db.commit()
    return ids
