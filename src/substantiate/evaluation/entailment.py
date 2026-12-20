"""Macro-F1 and confusion matrix over the six relationship types."""

from collections import Counter
from collections.abc import Sequence


def confusion_matrix(
    gold: Sequence[str], predicted: Sequence[str], labels: Sequence[str]
) -> dict[str, dict[str, int]]:
    """matrix[gold_label][predicted_label] = count. Unknown labels raise."""
    if len(gold) != len(predicted):
        raise ValueError("gold and predicted must have the same length")
    known = set(labels)
    for label in [*gold, *predicted]:
        if label not in known:
            raise ValueError(f"label {label!r} is not in labels")
    counts = Counter(zip(gold, predicted, strict=True))
    return {g: {p: counts[(g, p)] for p in labels} for g in labels}


def macro_f1(
    gold: Sequence[str], predicted: Sequence[str], labels: Sequence[str]
) -> float:
    """Mean of per-label F1. A label with no gold and no prediction counts as 0.0.

    The mean is over `labels`, so a label that never occurs still pulls the mean
    down. Pass the label set you report, and do not pool across label mappings.
    """
    matrix = confusion_matrix(gold, predicted, labels)
    f1_scores = []
    for label in labels:
        true_positive = matrix[label][label]
        false_negative = sum(matrix[label].values()) - true_positive
        false_positive = sum(matrix[other][label] for other in labels) - true_positive
        denominator = 2 * true_positive + false_positive + false_negative
        f1_scores.append(0.0 if denominator == 0 else 2 * true_positive / denominator)
    return sum(f1_scores) / len(labels)
