from uuid import uuid4

import pytest

from substantiate.domain.answer_confidence import Confidence, answer_confidence
from substantiate.domain.enums import VerificationStatus
from substantiate.domain.sufficiency import ClaimState
from substantiate.domain.temporal import TemporalAssessment, TemporalStatus


def _claim(
    status: VerificationStatus = VerificationStatus.SUPPORTED,
    *,
    sources: int = 2,
    required: int = 2,
    credible: bool = True,
) -> ClaimState:
    return ClaimState(
        claim_id=uuid4(),
        status=status,
        corroborating_sources=sources,
        required_sources=required,
        has_credible_support=credible,
        temporal=TemporalAssessment(
            status=TemporalStatus.WITHIN_SCOPE, age_days=3, reason="test"
        ),
    )


SUPPORTED = VerificationStatus.SUPPORTED
PARTIAL = VerificationStatus.PARTIALLY_SUPPORTED


def test_no_supported_claim_is_none() -> None:
    claims = [
        _claim(VerificationStatus.INSUFFICIENT),
        _claim(VerificationStatus.PENDING),
    ]

    assert answer_confidence(claims, gap_count=0) is Confidence.NONE


def test_no_claims_is_none() -> None:
    assert answer_confidence([], gap_count=0) is Confidence.NONE


def test_every_claim_well_corroborated_and_no_gaps_is_high() -> None:
    claims = [_claim(), _claim()]

    assert answer_confidence(claims, gap_count=0) is Confidence.HIGH


def test_a_gap_lowers_high_to_medium() -> None:
    claims = [_claim(), _claim()]

    assert answer_confidence(claims, gap_count=1) is Confidence.MEDIUM


def test_a_claim_short_of_independent_sources_is_medium() -> None:
    claims = [_claim(), _claim(sources=1, required=2)]

    assert answer_confidence(claims, gap_count=0) is Confidence.MEDIUM


def test_a_claim_without_credible_support_is_medium() -> None:
    claims = [_claim(), _claim(credible=False)]

    assert answer_confidence(claims, gap_count=0) is Confidence.MEDIUM


def test_partly_supported_claim_is_medium_when_most_are_supported() -> None:
    claims = [_claim(), _claim(), _claim(PARTIAL)]

    assert answer_confidence(claims, gap_count=0) is Confidence.MEDIUM


def test_a_contradicted_claim_is_low() -> None:
    claims = [_claim(), _claim(VerificationStatus.CONTRADICTED)]

    assert answer_confidence(claims, gap_count=0) is Confidence.LOW


@pytest.mark.parametrize(
    ("statuses", "expected"),
    [
        (
            [SUPPORTED, VerificationStatus.PENDING],
            Confidence.MEDIUM,
        ),  # 1 of 2: exactly half
        ([SUPPORTED, SUPPORTED, VerificationStatus.PENDING], Confidence.MEDIUM),
        (
            [SUPPORTED, VerificationStatus.PENDING, VerificationStatus.PENDING],
            Confidence.LOW,
        ),
    ],
)
def test_share_of_fully_supported_claims_sets_low_or_medium(
    statuses: list[VerificationStatus], expected: Confidence
) -> None:
    claims = [_claim(status) for status in statuses]

    assert answer_confidence(claims, gap_count=0) is expected
