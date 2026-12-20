import pytest

from substantiate.evaluation.entailment import confusion_matrix, macro_f1

LABELS = ["supports", "contradicts"]


def test_confusion_matrix_counts_each_gold_predicted_pair() -> None:
    gold = ["supports", "supports", "contradicts", "contradicts"]
    predicted = ["supports", "contradicts", "contradicts", "contradicts"]

    matrix = confusion_matrix(gold, predicted, LABELS)

    assert matrix == {
        "supports": {"supports": 1, "contradicts": 1},
        "contradicts": {"supports": 0, "contradicts": 2},
    }


def test_macro_f1_hand_computed() -> None:
    # supports: TP=1 FP=0 FN=1 -> F1 = 2/(2+0+1) = 2/3
    # contradicts: TP=2 FP=1 FN=0 -> F1 = 4/(4+1+0) = 4/5
    gold = ["supports", "supports", "contradicts", "contradicts"]
    predicted = ["supports", "contradicts", "contradicts", "contradicts"]

    assert macro_f1(gold, predicted, LABELS) == pytest.approx((2 / 3 + 4 / 5) / 2)


def test_perfect_predictions_give_macro_f1_one() -> None:
    assert (
        macro_f1(["supports", "contradicts"], ["supports", "contradicts"], LABELS)
        == 1.0
    )


def test_label_never_predicted_or_gold_scores_zero() -> None:
    # "contradicts" never appears: its F1 is 0 and pulls the macro mean down.
    assert macro_f1(["supports"], ["supports"], LABELS) == pytest.approx(0.5)


def test_unknown_label_is_rejected() -> None:
    with pytest.raises(ValueError, match="not in labels"):
        confusion_matrix(["maybe"], ["supports"], LABELS)


def test_length_mismatch_is_rejected() -> None:
    with pytest.raises(ValueError, match="same length"):
        macro_f1(["supports"], [], LABELS)
