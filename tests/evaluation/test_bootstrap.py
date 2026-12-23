from collections.abc import Sequence

import pytest

from substantiate.evaluation.bootstrap import (
    bootstrap_mean_ci,
    paired_bootstrap_difference,
)


def test_constant_values_give_a_zero_width_interval() -> None:
    interval = bootstrap_mean_ci([0.5] * 20, n_resamples=200)

    assert interval.mean == pytest.approx(0.5)
    assert interval.low == pytest.approx(0.5)
    assert interval.high == pytest.approx(0.5)


def test_interval_brackets_the_mean_and_shrinks_with_more_data() -> None:
    small = bootstrap_mean_ci([0.0, 1.0] * 10, n_resamples=500, seed=1)
    large = bootstrap_mean_ci([0.0, 1.0] * 500, n_resamples=500, seed=1)

    assert small.low <= small.mean <= small.high
    assert small.mean == pytest.approx(0.5)
    assert (large.high - large.low) < (small.high - small.low)


def test_same_seed_gives_same_interval() -> None:
    values = [0.1, 0.9, 0.4, 0.7]

    assert bootstrap_mean_ci(values, seed=3) == bootstrap_mean_ci(values, seed=3)


def test_paired_difference_of_identical_systems_is_zero() -> None:
    scores = [0.2, 0.8, 0.5]

    interval = paired_bootstrap_difference(scores, scores, n_resamples=100)

    assert interval.mean == 0.0
    assert interval.low == 0.0
    assert interval.high == 0.0


def test_paired_difference_detects_a_consistent_gap() -> None:
    a = [0.9, 0.8, 0.95, 0.85]
    b = [0.5, 0.4, 0.55, 0.45]

    interval = paired_bootstrap_difference(a, b, n_resamples=300)

    assert interval.mean == pytest.approx(0.4)
    assert interval.low > 0.0  # the gap is clear of zero


def test_empty_and_mismatched_inputs_are_rejected() -> None:
    with pytest.raises(ValueError, match="at least one"):
        bootstrap_mean_ci([])
    with pytest.raises(ValueError, match="same length"):
        paired_bootstrap_difference([1.0], [1.0, 2.0])


def test_statistic_bootstrap_skips_undefined_resamples() -> None:
    from substantiate.evaluation.bootstrap import bootstrap_statistic_ci

    def mean_if_mixed(values: Sequence[float]) -> float | None:
        return sum(values) / len(values) if len(set(values)) > 1 else None

    interval = bootstrap_statistic_ci([0.0, 1.0, 1.0, 0.0, 1.0], mean_if_mixed, seed=3)
    assert interval.low <= interval.mean <= interval.high
    with pytest.raises(ValueError, match="undefined on the full sample"):
        bootstrap_statistic_ci([1.0, 1.0], mean_if_mixed)
