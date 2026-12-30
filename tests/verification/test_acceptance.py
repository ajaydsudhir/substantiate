"""Acceptance: the one rule that sets a claim's status from its judged verdicts."""

from uuid import uuid4

from substantiate.domain.claims import EvidenceRelationship
from substantiate.domain.enums import (
    RelationshipType,
    SourceTier,
    VerificationMethod,
    VerificationStatus,
)
from substantiate.verification.acceptance import Judged, claim_status
from substantiate.verification.relationship import status_for

PRIMARY = SourceTier.PRIMARY
SECONDARY = SourceTier.SECONDARY
SUP = RelationshipType.SUPPORTS
CON = RelationshipType.CONTRADICTS


def judged(kind: RelationshipType, origin: str, tier: SourceTier = PRIMARY) -> Judged:
    rel = EvidenceRelationship(
        claim_id=uuid4(),
        evidence_id=uuid4(),
        relationship_type=kind,
        explanation="test",
        verification_method=VerificationMethod.RULE,
        verification_status=status_for(kind),
    )
    return Judged(rel, origin, tier)


def test_no_verdict_is_pending() -> None:
    assert claim_status([]) is VerificationStatus.PENDING


def test_primary_support_decides_over_a_secondary_contradiction() -> None:
    status = claim_status([judged(SUP, "a", PRIMARY), judged(CON, "b", SECONDARY)])

    assert status is VerificationStatus.SUPPORTED


def test_primary_contradiction_marks_the_claim_contradicted() -> None:
    status = claim_status([judged(CON, "a", PRIMARY), judged(SUP, "b", SECONDARY)])

    assert status is VerificationStatus.CONTRADICTED


def test_primary_support_and_primary_contradiction_are_a_contested_claim() -> None:
    status = claim_status([judged(SUP, "a"), judged(CON, "b")])

    assert status is VerificationStatus.CONTRADICTED


def test_same_work_on_both_sides_is_contested() -> None:
    assert claim_status([judged(SUP, "a"), judged(CON, "a")]) is (
        VerificationStatus.CONTRADICTED
    )


def test_unsupported_claim_is_insufficient() -> None:
    status = claim_status([judged(RelationshipType.DOES_NOT_ADDRESS, "a")])

    assert status is VerificationStatus.INSUFFICIENT


def test_partial_support_is_partially_supported() -> None:
    status = claim_status([judged(RelationshipType.PARTIALLY_SUPPORTS, "a")])

    assert status is VerificationStatus.PARTIALLY_SUPPORTED
