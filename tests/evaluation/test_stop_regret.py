import pytest

from substantiate.evaluation.stop_regret import stop_regret


def test_hand_computed_regret_per_question_and_mean() -> None:
    stopped = {"q1": 0.5, "q2": 1.0, "q3": 0.0}
    longer = {"q1": 1.0, "q2": 1.0, "q3": 0.25}

    result = stop_regret(stopped, longer)

    # regrets: q1 = 1.0 - 0.5 = 0.5, q2 = 0.0, q3 = 0.25 - 0.0 = 0.25
    assert result.per_question == {"q1": 0.5, "q2": 0.0, "q3": 0.25}
    assert result.mean == pytest.approx(0.25)  # (0.5 + 0.0 + 0.25) / 3
    assert result.stopped_worse_share == pytest.approx(2 / 3)  # q1 and q3


def test_only_shared_questions_are_compared() -> None:
    result = stop_regret({"q1": 0.0, "q9": 1.0}, {"q1": 1.0, "q7": 0.0})

    assert result.per_question == {"q1": 1.0}
    assert result.mean == 1.0


def test_a_negative_regret_means_the_stopped_run_was_better() -> None:
    result = stop_regret({"q1": 1.0}, {"q1": 0.75})

    assert result.per_question == {"q1": -0.25}
    assert result.stopped_worse_share == 0.0


def test_no_shared_questions_is_an_error() -> None:
    with pytest.raises(ValueError):
        stop_regret({"a": 1.0}, {"b": 1.0})
