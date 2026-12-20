"""Percentile bootstrap confidence intervals, and paired bootstrap for differences.

Seeded, so the same inputs and seed give the same interval.
"""

import random
from collections.abc import Sequence
from dataclasses import dataclass


@dataclass(frozen=True)
class Interval:
    mean: float
    low: float
    high: float


def _percentile(sorted_values: Sequence[float], q: float) -> float:
    position = q * (len(sorted_values) - 1)
    lower = int(position)
    upper = min(lower + 1, len(sorted_values) - 1)
    weight = position - lower
    return sorted_values[lower] * (1 - weight) + sorted_values[upper] * weight


def bootstrap_mean_ci(
    values: Sequence[float],
    *,
    n_resamples: int = 2000,
    confidence: float = 0.95,
    seed: int = 0,
) -> Interval:
    if not values:
        raise ValueError("at least one value is required")
    if not 0 < confidence < 1:
        raise ValueError("confidence must be between 0 and 1")
    rng = random.Random(seed)
    n = len(values)
    means = sorted(
        sum(values[rng.randrange(n)] for _ in range(n)) / n for _ in range(n_resamples)
    )
    tail = (1 - confidence) / 2
    return Interval(
        mean=sum(values) / n,
        low=_percentile(means, tail),
        high=_percentile(means, 1 - tail),
    )


def paired_bootstrap_difference(
    a: Sequence[float],
    b: Sequence[float],
    *,
    n_resamples: int = 2000,
    confidence: float = 0.95,
    seed: int = 0,
) -> Interval:
    """Interval for mean(a - b), resampling the same items in both systems."""
    if len(a) != len(b):
        raise ValueError("paired samples must have the same length")
    return bootstrap_mean_ci(
        [x - y for x, y in zip(a, b, strict=True)],
        n_resamples=n_resamples,
        confidence=confidence,
        seed=seed,
    )
