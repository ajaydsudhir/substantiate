"""Acceptance: the one rule that gives a claim its status from its verdicts.

The Verifier is the only acceptor (ADR 0027). The Writer proposes claims, the judge
(verification.cascade) gives a verdict per (claim, passage), and this rule alone sets
the status. Extraction and claim settlement both call it, so no second rule exists.

Rules, in order:
1. No verdicts: PENDING (nothing has been judged yet).
2. A primary source supports and no primary source contradicts: SUPPORTED. The primary
   decides; the disagreeing secondary or tertiary sources stay as relationships.
3. Some source group contradicts (see contradiction.detect): CONTRADICTED. Both sides
   stay as relationships.
4. Otherwise the verdicts decide: SUPPORTED, PARTIALLY_SUPPORTED, or INSUFFICIENT when
   no passage supports the claim (kept, so a later round can search for it).
"""

from collections.abc import Sequence
from dataclasses import dataclass

from substantiate.domain.claims import EvidenceRelationship
from substantiate.domain.enums import (
    RelationshipType,
    SourceTier,
    VerificationStatus,
)
from substantiate.verification.contradiction import Stance, detect


@dataclass(frozen=True)
class Judged:
    """One verdict with the source it judged: its origin (work) and its tier.

    A source the caller does not know counts as PRIMARY, so a conflict with it stays a
    contradiction (the conservative choice).
    """

    relationship: EvidenceRelationship
    origin: str
    tier: SourceTier


def claim_status(judged: Sequence[Judged]) -> VerificationStatus:
    if not judged:
        return VerificationStatus.PENDING
    primary = [
        j.relationship.relationship_type for j in judged if j.tier is SourceTier.PRIMARY
    ]
    if (
        RelationshipType.SUPPORTS in primary
        and RelationshipType.CONTRADICTS not in primary
    ):
        return VerificationStatus.SUPPORTED
    report = detect(Stance(j.origin, j.relationship.relationship_type) for j in judged)
    if report.contradicting_works:
        return VerificationStatus.CONTRADICTED
    statuses = {j.relationship.verification_status for j in judged}
    if VerificationStatus.SUPPORTED in statuses:
        return VerificationStatus.SUPPORTED
    if VerificationStatus.PARTIALLY_SUPPORTED in statuses:
        return VerificationStatus.PARTIALLY_SUPPORTED
    return VerificationStatus.INSUFFICIENT
