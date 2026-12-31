"""The CI regression gate (task 12.3). Fixture metrics only: no model, no run."""

from pathlib import Path

import pytest

from substantiate.evaluation.thresholds import main

FIXTURES = Path(__file__).parents[1] / "fixtures" / "evaluation"
BASELINE = FIXTURES / "baseline_metrics.json"
REGRESSED = FIXTURES / "regressed_metrics.json"
EXAMPLE = FIXTURES / "thresholds_example.json"


def _outcomes(out: str, outcome: str) -> list[str]:
    """Lines whose outcome column (the first word) is `outcome`."""
    return [line for line in out.splitlines() if line.split()[:1] == [outcome]]


def test_baseline_fixture_passes_the_example_limits(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert main(["check", str(BASELINE), str(EXAMPLE)]) == 0
    assert not _outcomes(capsys.readouterr().out, "fail")


def test_regression_fixture_fails_the_example_limits(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert main(["check", str(REGRESSED), str(EXAMPLE)]) == 1
    failed = _outcomes(capsys.readouterr().out, "fail")
    assert [line.split()[1] for line in failed] == ["citation_pass_rate"]


def test_shipped_limits_are_unset_so_the_gate_passes_and_says_so(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert main(["check", str(BASELINE)]) == 0
    out = capsys.readouterr().out
    assert "unset" in out
    assert not _outcomes(out, "fail")
