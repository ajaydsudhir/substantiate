"""Answer confidence: a rule over verified counts, independence and gaps.

Not a model self-rating. Rule v1, first match wins:
1. none: no claim is supported or partly supported.
2. low: a claim is contradicted, or fewer than half the claims are fully supported.
3. medium: some claims are not fully supported, or every claim is fully supported
   but a gap remains or a supported claim lacks its independent sources or a
   credible source.
4. high: every claim is fully supported, each with its required independent
   sources and a credible source, and no gaps remain.

The levels are not probabilities. They become a percentage only after calibration
against the gold set (plan step 242).
"""

from collections.abc import Sequence
from enum import StrEnum

from substantiate.domain.enums import VerificationStatus
from substantiate.domain.sufficiency import ClaimState

_PARTLY_OR_SUPPORTED = {
    VerificationStatus.SUPPORTED,
    VerificationStatus.PARTIALLY_SUPPORTED,
}


class Confidence(StrEnum):
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"
    NONE = "none"


def _well_corroborated(claim: ClaimState) -> bool:
    return (
        claim.corroborating_sources >= claim.required_sources
        and claim.has_credible_support
    )


def answer_confidence(claims: Sequence[ClaimState], gap_count: int) -> Confidence:
    if not any(c.status in _PARTLY_OR_SUPPORTED for c in claims):
        return Confidence.NONE
    if any(c.status is VerificationStatus.CONTRADICTED for c in claims):
        return Confidence.LOW

    fully = [c for c in claims if c.status is VerificationStatus.SUPPORTED]
    share = len(fully) / len(claims)
    if share < 0.5:
        return Confidence.LOW
    if share < 1:
        return Confidence.MEDIUM
    if gap_count or not all(_well_corroborated(c) for c in fully):
        return Confidence.MEDIUM
    return Confidence.HIGH
