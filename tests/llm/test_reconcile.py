import json
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from substantiate.llm.reconcile import Reconciliation, main, sum_logged_cost


def line(event: str, day: str, cost: str | None = None) -> str:
    record: dict[str, str] = {"event": event, "timestamp": f"{day}T10:00:00Z"}
    if cost is not None:
        record["cost_usd"] = cost
    return json.dumps(record)


@pytest.fixture
def log_file(tmp_path: Path) -> Path:
    path = tmp_path / "llm.jsonl"
    path.write_text(
        "\n".join(
            [
                line("llm_attempt", "2026-12-01", "0.10"),
                line("llm_attempt", "2026-12-05", "0.20"),
                line("llm_attempt", "2026-12-09", "0.30"),
                line("other_event", "2026-12-05"),
                "",
            ]
        ),
        encoding="utf-8",
    )
    return path


def test_sums_only_llm_attempts_inside_the_date_range(log_file: Path) -> None:
    total = sum_logged_cost(log_file, start=date(2026, 12, 2), end=date(2026, 12, 9))

    assert total == Decimal("0.50")  # 12-05 and 12-09, both ends included


def test_difference_and_relative_error() -> None:
    result = Reconciliation(logged_usd=Decimal("1.05"), dashboard_usd=Decimal("1.00"))

    assert result.difference_usd == Decimal("0.05")
    assert result.relative == Decimal("0.05")


def test_zero_dashboard_with_logged_cost_is_infinite_error() -> None:
    result = Reconciliation(logged_usd=Decimal("0.01"), dashboard_usd=Decimal(0))

    assert result.relative == Decimal("Infinity")


def test_cli_exits_zero_within_tolerance(
    log_file: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code = main(
        [
            "--logs",
            str(log_file),
            "--start",
            "2026-12-01",
            "--end",
            "2026-12-09",
            "--dashboard-usd",
            "0.60",
        ]
    )

    assert code == 0
    assert "OK" in capsys.readouterr().out


def test_cli_exits_two_when_mismatched(
    log_file: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code = main(
        [
            "--logs",
            str(log_file),
            "--start",
            "2026-12-01",
            "--end",
            "2026-12-09",
            "--dashboard-usd",
            "1.00",
        ]
    )

    assert code == 2
    assert "MISMATCH" in capsys.readouterr().out
