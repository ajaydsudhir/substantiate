from collections.abc import Iterator
from datetime import UTC, datetime
from decimal import Decimal
from uuid import UUID, uuid4

import pytest
from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session

from substantiate.domain.claims import Claim, EvidenceRelationship
from substantiate.domain.enums import (
    Modality,
    RelationshipType,
    SourceType,
    VerificationMethod,
    VerificationStatus,
)
from substantiate.domain.evidence import Evidence, Source, content_hash
from substantiate.domain.investigation import Investigation, Stage, TraceEvent
from substantiate.storage.orm import (
    ClaimRow,
    EvidenceRelationshipRow,
    EvidenceRow,
    InvestigationRow,
    SourceRow,
    TraceEventRow,
)
from substantiate.storage.repositories import EvidenceRepository, SourceRepository
from substantiate.storage.session_repository import SessionRepository


@pytest.fixture
def session(migrated_engine: Engine) -> Iterator[Session]:
    with Session(migrated_engine) as db:
        yield db
        db.rollback()


def _seed_knowledge(session: Session) -> UUID:
    """One source and one evidence row in the persistent schema. Returns evidence id."""
    source, _ = SourceRepository(session).get_or_add(
        Source(
            id=uuid4(),
            source_type=SourceType.OFFICIAL_REPORT,
            origin="https://example.org/annual-report",
        )
    )
    text = "Operating margin was 14 percent."
    evidence = Evidence(
        id=uuid4(),
        source_id=source.id,
        content=text,
        modality=Modality.TEXT,
        extraction_method="pdfplumber",
        content_hash=content_hash(text),
    )
    stored, _ = EvidenceRepository(session).get_or_add(evidence)
    return stored.id


def _seed_session(session: Session, session_id: UUID, evidence_id: UUID) -> UUID:
    """One investigation with a claim, a relationship and a trace event."""
    repo = SessionRepository(session)
    investigation = Investigation(
        id=uuid4(),
        session_id=session_id,
        query="What was the operating margin?",
        created_at=datetime(2026, 12, 13, 9, 0, tzinfo=UTC),
    )
    repo.add_investigation(investigation)
    claim = Claim(
        id=uuid4(),
        investigation_id=investigation.id,
        text="The operating margin was 14 percent.",
        claim_type="factual",
    )
    repo.add_claim(claim)
    repo.add_relationship(
        EvidenceRelationship(
            claim_id=claim.id,
            evidence_id=evidence_id,
            relationship_type=RelationshipType.SUPPORTS,
            explanation="The sentence states the same figure.",
            verification_method=VerificationMethod.RULE,
            verification_status=VerificationStatus.SUPPORTED,
        )
    )
    repo.add_trace_event(
        TraceEvent(
            id=uuid4(),
            investigation_id=investigation.id,
            sequence=0,
            stage=Stage.VERIFY,
            decision={"checked": 1},
            cost_usd=Decimal("0.0010"),
        )
    )
    return investigation.id


def _count(session: Session, model: type, **where: object) -> int:
    query = select(func.count()).select_from(model)
    for column, value in where.items():
        query = query.where(getattr(model, column) == value)
    return session.scalar(query) or 0


def test_investigation_round_trips(session: Session) -> None:
    investigation = Investigation(
        id=uuid4(),
        session_id=uuid4(),
        query="Is the claim still true?",
        created_at=datetime(2026, 12, 13, 9, 0, tzinfo=UTC),
    )
    repo = SessionRepository(session)

    repo.add_investigation(investigation)

    assert repo.get_investigation(investigation.id) == investigation


def test_purge_removes_one_session_and_its_children(session: Session) -> None:
    evidence_id = _seed_knowledge(session)
    doomed = uuid4()
    kept = uuid4()
    doomed_inv = _seed_session(session, doomed, evidence_id)
    kept_inv = _seed_session(session, kept, evidence_id)

    removed = SessionRepository(session).purge(doomed)

    assert removed == 1
    assert _count(session, InvestigationRow, id=doomed_inv) == 0
    assert _count(session, ClaimRow, investigation_id=doomed_inv) == 0
    assert _count(session, TraceEventRow, investigation_id=doomed_inv) == 0
    assert _count(session, EvidenceRelationshipRow, evidence_id=evidence_id) == 1
    assert _count(session, InvestigationRow, id=kept_inv) == 1
    assert _count(session, TraceEventRow, investigation_id=kept_inv) == 1


def test_purge_leaves_persistent_rows_untouched(session: Session) -> None:
    evidence_id = _seed_knowledge(session)
    session_id = uuid4()
    _seed_session(session, session_id, evidence_id)
    sources_before = _count(session, SourceRow)
    evidence_before = _count(session, EvidenceRow)

    SessionRepository(session).purge(session_id)

    assert _count(session, SourceRow) == sources_before == 1
    assert _count(session, EvidenceRow) == evidence_before == 1
    assert EvidenceRepository(session).get(evidence_id) is not None


def test_purge_of_unknown_session_deletes_nothing(session: Session) -> None:
    evidence_id = _seed_knowledge(session)
    _seed_session(session, uuid4(), evidence_id)

    assert SessionRepository(session).purge(uuid4()) == 0
    assert _count(session, InvestigationRow) == 1


def test_prior_verdicts_returns_only_this_sessions_verdicts(session: Session) -> None:
    evidence_id = _seed_knowledge(session)
    mine = uuid4()
    _seed_session(session, mine, evidence_id)
    _seed_session(session, uuid4(), evidence_id)

    verdicts = SessionRepository(session).prior_verdicts(mine)

    assert len(verdicts) == 1
    text, relationship = verdicts[0]
    assert text == "The operating margin was 14 percent."
    assert relationship.evidence_id == evidence_id
    assert relationship.verification_status is VerificationStatus.SUPPORTED
