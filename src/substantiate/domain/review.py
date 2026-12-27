"""Decision points where a run pauses for a person (ADR 0018). Pure rules, no I/O.

A run pauses when it reaches one of these points and review is on for it:
- conflict: a claim is contradicted by evidence the run found, and no review of that
  claim has happened yet;
- stalled: the loop would stop without an answer because nothing new was found, and
  budget remains;
- before answer: the run is about to answer, and the investigation asked for a review
  first (off by default).

Each point has a key. A key is recorded once it has been reviewed, so a resumed run
does not pause again for the same point.
"""

from collections.abc import Iterable
from enum import StrEnum
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from substantiate.domain.claims import Claim, EvidenceRelationship
from substantiate.domain.enums import RelationshipType, VerificationStatus

HINT_MAX_CHARS = 200


class _Model(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class ReviewReason(StrEnum):
    CONFLICT = "conflict"
    STALLED = "stalled"
    BEFORE_ANSWER = "before_answer"


class ReviewCandidate(_Model):
    """One piece of evidence a claim was judged against, with the verifier's label."""

    evidence_id: UUID
    relationship_type: RelationshipType
    verification_status: VerificationStatus
    explanation: str = Field(min_length=1)


class ReviewRequest(_Model):
    key: str = Field(min_length=1)
    reason: ReviewReason
    claim_id: UUID | None = None
    claim_text: str | None = None
    candidates: tuple[ReviewCandidate, ...] = ()


def conflict_key(claim_id: UUID) -> str:
    return f"conflict:{claim_id}"


def stalled_key(iteration: int) -> str:
    return f"stalled:{iteration}"


BEFORE_ANSWER_KEY = "before_answer"


def find_review_request(
    *,
    claims: Iterable[Claim],
    relationships: Iterable[EvidenceRelationship],
    reviewed: frozenset[str],
    stalled: bool,
    budget_left: bool,
    iteration: int,
    about_to_answer: bool,
    before_answer: bool,
) -> ReviewRequest | None:
    """The first decision point that applies and has not been reviewed, or None.

    Conflicts come first: they name a claim the person can act on. A stall needs
    budget left, because with none left the run must answer. `about_to_answer` is set
    when the loop has finished (sufficient or stalled), so the before-answer point
    comes after the other checks.
    """
    all_relationships = list(relationships)
    for claim in claims:
        key = conflict_key(claim.id)
        if claim.verification_status is not VerificationStatus.CONTRADICTED:
            continue
        if key in reviewed:
            continue
        candidates = tuple(
            ReviewCandidate(
                evidence_id=rel.evidence_id,
                relationship_type=rel.relationship_type,
                verification_status=rel.verification_status,
                explanation=rel.explanation,
            )
            for rel in all_relationships
            if rel.claim_id == claim.id
        )
        return ReviewRequest(
            key=key,
            reason=ReviewReason.CONFLICT,
            claim_id=claim.id,
            claim_text=claim.text,
            candidates=candidates,
        )

    key = stalled_key(iteration)
    if stalled and budget_left and key not in reviewed:
        return ReviewRequest(key=key, reason=ReviewReason.STALLED)

    if before_answer and about_to_answer and BEFORE_ANSWER_KEY not in reviewed:
        return ReviewRequest(key=BEFORE_ANSWER_KEY, reason=ReviewReason.BEFORE_ANSWER)

    return None


# Actions a person can take at a decision point (ADR 0018). Each is checked against
# the pending request and the run state by orchestration.decisions. None of them sets
# a verifier label.
class SelectEvidence(_Model):
    """Judge this candidate passage for the claim under review. A verdict still comes
    from the verifier; a selection never makes a passage support on its own."""

    type: Literal["select"] = "select"
    claim_id: UUID
    evidence_id: UUID


class DropEvidence(_Model):
    """Leave this candidate out of the claim: it is no longer counted or cited."""

    type: Literal["drop"] = "drop"
    claim_id: UUID
    evidence_id: UUID


class ConfirmClaim(_Model):
    """A person accepts that the claim has enough evidence. Ends the loop for it, and
    the answer says so. The status is still the rule's status."""

    type: Literal["confirm"] = "confirm"
    claim_id: UUID


class RequestSearch(_Model):
    """Search again for this claim, optionally with a hint added to the query."""

    type: Literal["search"] = "search"
    claim_id: UUID
    hint: str | None = Field(default=None, max_length=HINT_MAX_CHARS)


ReviewAction = Annotated[
    SelectEvidence | DropEvidence | ConfirmClaim | RequestSearch,
    Field(discriminator="type"),
]
