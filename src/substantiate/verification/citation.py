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


# Box checks (9.4). A box is (x0, y0, x1, y1) with a top-left origin. Image boxes are
# fractions of the image; page boxes are in the page's units (PDF points).
Box = tuple[float, float, float, float]

# A cited box must have at least this share of its own area inside the element.
MIN_OVERLAP_SHARE: float = 0.5


def inside_fraction_page(box: Box) -> bool:
    """True when a fraction box lies on the image: edges in [0, 1], no zero area."""
    x0, y0, x1, y1 = box
    return 0 <= x0 < x1 <= 1 and 0 <= y0 < y1 <= 1


def inside_page(box: Box, width: float, height: float) -> bool:
    """True when a box lies on a page of the given size, with no zero area."""
    x0, y0, x1, y1 = box
    return 0 <= x0 < x1 <= width and 0 <= y0 < y1 <= height


def overlaps_element(cited: Box, element: Box) -> bool:
    """True when MIN_OVERLAP_SHARE or more of the cited box is inside the element."""
    x0, y0, x1, y1 = cited
    cited_area = (x1 - x0) * (y1 - y0)
    if cited_area <= 0:
        return False
    width = min(x1, element[2]) - max(x0, element[0])
    height = min(y1, element[3]) - max(y0, element[1])
    if width <= 0 or height <= 0:
        return False
    return width * height / cited_area >= MIN_OVERLAP_SHARE
