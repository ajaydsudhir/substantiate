"""Source tier accuracy and claim and evidence coverage."""

from collections.abc import Sequence


def tier_accuracy(gold_tiers: Sequence[str], predicted_tiers: Sequence[str]) -> float:
    """Share of sources whose predicted tier equals the labelled tier."""
    if len(gold_tiers) != len(predicted_tiers):
        raise ValueError("gold and predicted must have the same length")
    if not gold_tiers:
        raise ValueError("at least one source is required")
    matches = sum(g == p for g, p in zip(gold_tiers, predicted_tiers, strict=True))
    return matches / len(gold_tiers)


def claim_coverage(claim_supported: Sequence[bool]) -> float:
    """Share of claims with at least one supporting evidence item."""
    if not claim_supported:
        raise ValueError("at least one claim is required")
    return sum(claim_supported) / len(claim_supported)


def evidence_coverage(gold: set[str], found: set[str]) -> float:
    """Share of gold evidence ids that were retrieved. No gold gives 1.0."""
    if not gold:
        return 1.0
    return len(gold & found) / len(gold)
