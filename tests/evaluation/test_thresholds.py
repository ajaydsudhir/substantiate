"""Regression thresholds: data loads, unset limits never pass, failures are reported."""

import json
from pathlib import Path

import pytest

from substantiate.evaluation import thresholds as th
from substantiate.evaluation.thresholds import Outcome, Threshold


def test_tracked_file_has_every_gate_metric_and_is_unset_until_r3() -> None:
    loaded = th.load()

    assert set(loaded) == {
        "citation_pass_rate",
        "unsupported_claim_rate",
        "quote_check_failure_rate",
        "cost_per_question_usd",
        "latency_p95_seconds",
    }
    assert all(t.limit is None for t in loaded.values())


def test_unset_limit_reports_unset_not_pass() -> None:
    assert Threshold("cost", "max", None).check(0.0) is Outcome.UNSET


def test_max_and_min_directions() -> None:
    assert Threshold("rate", "max", 0.1).check(0.1) is Outcome.PASS
    assert Threshold("rate", "max", 0.1).check(0.11) is Outcome.FAIL
    assert Threshold("pass", "min", 0.9).check(0.9) is Outcome.PASS
    assert Threshold("pass", "min", 0.9).check(0.89) is Outcome.FAIL


def test_missing_metric_is_reported_as_missing() -> None:
    assert Threshold("rate", "max", 0.1).check(None) is Outcome.MISSING


def test_check_covers_every_threshold() -> None:
    limits = {"a": Threshold("a", "max", 1.0), "b": Threshold("b", "min", 0.5)}

    result = th.check({"a": 0.5}, limits)

    assert result == {"a": Outcome.PASS, "b": Outcome.MISSING}


@pytest.mark.parametrize(
    "kwargs",
    [
        {"metric": "", "direction": "max", "limit": 1.0},
        {"metric": "x", "direction": "above", "limit": 1.0},
        {"metric": "x", "direction": "max", "limit": "1.0"},
    ],
)
def test_invalid_threshold_is_refused(kwargs: dict) -> None:
    with pytest.raises(ValueError):
        Threshold(**kwargs)


def test_unsupported_file_version_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "t.json"
    path.write_text(json.dumps({"version": 2, "metrics": {}}))

    with pytest.raises(ValueError):
        th.load(path)


def test_cli_fails_on_regression_and_on_missing_metric(tmp_path: Path) -> None:
    metrics = tmp_path / "m.json"
    metrics.write_text(json.dumps({"citation_pass_rate": 0.5}))

    # Limits are unset, so every present metric is UNSET and absent ones MISSING.
    assert th.main(["check", str(metrics)]) == 1
    assert th.main(["bogus"]) == 2
