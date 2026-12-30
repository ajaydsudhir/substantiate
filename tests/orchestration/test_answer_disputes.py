"""Disputes: a lower-tier source that contradicts a claim is named in the answer."""

from uuid import uuid4

from substantiate.domain.claims import Claim, EvidenceRelationship
from substantiate.domain.enums import (
    AnswerStatus,
    Modality,
    RelationshipType,
    SourceType,
    VerificationMethod,
    VerificationStatus,
)
from substantiate.orchestration.answer import dispute_lines
from substantiate.orchestration.state import SourceFacts
from substantiate.verification.answer import compose


def _claim(text: str) -> Claim:
    return Claim(
        id=uuid4(),
        investigation_id=uuid4(),
        text=text,
        claim_type="factual",
    )


def _rel(
    claim: Claim, evidence_id, relationship: RelationshipType
) -> EvidenceRelationship:  # type: ignore[no-untyped-def]
    return EvidenceRelationship(
        claim_id=claim.id,
        evidence_id=evidence_id,
        relationship_type=relationship,
        explanation="judged on the quote",
        verification_method=VerificationMethod.MODEL,
        verification_status=VerificationStatus.SUPPORTED,
        verifier_model="fake",
        prompt_version="v1",
    )


def _facts(origin: str, source_type: SourceType) -> SourceFacts:
    return SourceFacts(
        origin=origin,
        source_type=source_type,
        modality=Modality.TEXT,
        published_on=None,
    )


def test_secondary_contradiction_is_named_with_its_tier() -> None:
    claim = _claim("The house has 4 rooms.")
    primary_id, blog_id = uuid4(), uuid4()
    relationships = [
        _rel(claim, primary_id, RelationshipType.SUPPORTS),
        _rel(claim, blog_id, RelationshipType.CONTRADICTS),
    ]
    sources = {
        primary_id: _facts("doi:10.1000/a", SourceType.PEER_REVIEWED_PAPER),
        blog_id: _facts("https://blog.example.com/p", SourceType.BLOG_POST),
    }

    lines = dispute_lines([claim], relationships, sources)

    assert lines == [
        "https://blog.example.com/p (tertiary) disagrees with: The house has 4 rooms."
    ]


def test_primary_contradiction_is_not_listed_as_a_dispute() -> None:
    claim = _claim("The house has 4 rooms.")
    paper_id = uuid4()
    relationships = [_rel(claim, paper_id, RelationshipType.CONTRADICTS)]
    sources = {paper_id: _facts("doi:10.1000/b", SourceType.PEER_REVIEWED_PAPER)}

    assert dispute_lines([claim], relationships, sources) == []


def test_compose_puts_disputes_after_the_body_and_before_the_notes() -> None:
    text = compose(
        AnswerStatus.STRONG,
        "The house has 4 rooms.",
        gaps=["one worker failed"],
        notes=["checked by reviewer"],
        disputes=["https://blog.example.com/p (tertiary) disagrees with: x"],
    )

    body_at = text.index("The house has 4 rooms.")
    dispute_at = text.index("Disputed by a source of lower tier:")
    note_at = text.index("Reviewer confirmed:")
    gap_at = text.index("Gaps:")
    assert body_at < dispute_at < note_at < gap_at
