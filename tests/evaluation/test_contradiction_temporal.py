import pytest

from substantiate.evaluation.contradiction_temporal import (
    flag_precision_recall,
    temporal_correctness,
)


def test_contradiction_precision_and_recall_hand_computed() -> None:
    # Gold contradicted: items 0, 1, 2. Predicted: 0, 1, 3.
    gold = [True, True, True, False]
    predicted = [True, True, False, True]

    scores = flag_precision_recall(gold, predicted)

    assert scores.precision == pytest.approx(2 / 3)
    assert scores.recall == pytest.approx(2 / 3)


def test_no_predicted_positives_is_zero_precision_when_gold_has_positives() -> None:
    scores = flag_precision_recall([True], [False])

    assert scores.precision == 0.0
    assert scores.recall == 0.0


def test_no_positives_anywhere_is_perfect() -> None:
    scores = flag_precision_recall([False, False], [False, False])

    assert scores.precision == 1.0
    assert scores.recall == 1.0


def test_temporal_correctness_is_share_of_matching_flags() -> None:
    assert (
        temporal_correctness([True, False, False, True], [True, False, True, True])
        == 0.75
    )


def test_temporal_correctness_rejects_empty_input() -> None:
    with pytest.raises(ValueError, match="at least one"):
        temporal_correctness([], [])
