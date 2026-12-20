import pytest

from substantiate.evaluation.assessment import (
    claim_coverage,
    evidence_coverage,
    tier_accuracy,
)


def test_tier_accuracy_counts_matching_tiers() -> None:
    assert tier_accuracy(["A", "B", "C", "A"], ["A", "B", "B", "A"]) == pytest.approx(
        0.75
    )


def test_tier_accuracy_length_mismatch_is_rejected() -> None:
    with pytest.raises(ValueError, match="same length"):
        tier_accuracy(["A"], [])


def test_claim_coverage_is_share_of_supported_claims() -> None:
    assert claim_coverage([True, False, True, True]) == pytest.approx(0.75)


def test_claim_coverage_needs_claims() -> None:
    with pytest.raises(ValueError, match="at least one"):
        claim_coverage([])


def test_evidence_coverage_is_share_of_gold_found() -> None:
    assert evidence_coverage(
        {"e1", "e2", "e3", "e4"}, {"e1", "e3", "x"}
    ) == pytest.approx(0.5)


def test_evidence_coverage_without_gold_is_one() -> None:
    assert evidence_coverage(set(), {"x"}) == 1.0
