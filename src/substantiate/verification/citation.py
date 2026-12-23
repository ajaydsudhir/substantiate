"""Citation check: every answer claim must cite evidence verified for that claim.

Pure rule, no model. A citation holds only when the verifier recorded a
supporting relationship (supported or partially supported) between the answer
claim's claim and the cited evidence. An answer sentence with no citation, or
with a citation that is not verified for it, is flagged rather than repaired.
"""

from collections.abc import Iterable
from dataclasses import dataclass, field
from uuid import UUID

from substantiate.domain.enums import VerificationStatus

SUPPORTING = frozenset(
    {VerificationStatus.SUPPORTED, VerificationStatus.PARTIALLY_SUPPORTED}
)


@dataclass(frozen=True)
class AnswerClaim:
    """One sentence of the answer, with the claim it answers and what it cites."""

    text: str
    claim_id: UUID | None
    cited_evidence: tuple[UUID, ...] = ()


@dataclass(frozen=True)
class CitationCheck:
    uncited: tuple[str, ...] = ()
    unverified: tuple[tuple[str, UUID], ...] = field(default=())

    @property
    def ok(self) -> bool:
        return not self.uncited and not self.unverified


def verified_pairs(
    relationships: Iterable[tuple[UUID, UUID, VerificationStatus]],
) -> frozenset[tuple[UUID, UUID]]:
    """(claim_id, evidence_id) pairs with a supporting verdict."""
    return frozenset(
        (claim_id, evidence_id)
        for claim_id, evidence_id, status in relationships
        if status in SUPPORTING
    )


def check_citations(
    answer: Iterable[AnswerClaim],
    supported: frozenset[tuple[UUID, UUID]],
) -> CitationCheck:
    uncited: list[str] = []
    unverified: list[tuple[str, UUID]] = []
    for sentence in answer:
        if not sentence.cited_evidence or sentence.claim_id is None:
            uncited.append(sentence.text)
            continue
        for evidence_id in sentence.cited_evidence:
            if (sentence.claim_id, evidence_id) not in supported:
                unverified.append((sentence.text, evidence_id))
    return CitationCheck(uncited=tuple(uncited), unverified=tuple(unverified))
