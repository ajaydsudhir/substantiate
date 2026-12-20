"""Contradiction detection and temporal correctness, as precision and recall."""

from collections.abc import Sequence
from dataclasses import dataclass


@dataclass(frozen=True)
class PrecisionRecall:
    precision: float
    recall: float


def flag_precision_recall(
    gold: Sequence[bool], predicted: Sequence[bool]
) -> PrecisionRecall:
    """Precision and recall of one flag, such as "claim is contradicted".

    No predicted positives gives precision 0.0 when there are gold positives,
    and 1.0 when there are none. No gold positives gives recall 1.0.
    """
    if len(gold) != len(predicted):
        raise ValueError("gold and predicted must have the same length")
    true_positive = sum(g and p for g, p in zip(gold, predicted, strict=True))
    predicted_positive = sum(predicted)
    gold_positive = sum(gold)
    precision = (
        true_positive / predicted_positive
        if predicted_positive
        else (1.0 if gold_positive == 0 else 0.0)
    )
    recall = true_positive / gold_positive if gold_positive else 1.0
    return PrecisionRecall(precision=precision, recall=recall)


def temporal_correctness(
    gold_outdated: Sequence[bool], predicted_outdated: Sequence[bool]
) -> float:
    """Share of items whose outdated flag matches the gold flag."""
    if len(gold_outdated) != len(predicted_outdated):
        raise ValueError("gold and predicted must have the same length")
    if not gold_outdated:
        raise ValueError("at least one item is required")
    matches = sum(
        g == p for g, p in zip(gold_outdated, predicted_outdated, strict=True)
    )
    return matches / len(gold_outdated)
