"""Step 271: report tables are generated from the summaries and are deterministic."""

import json
from pathlib import Path

from substantiate.evaluation import report_tables as rt


def _summary() -> dict[str, object]:
    return {
        "per_gold_status": {
            "limited": {
                "n": 2,
                "evidence_first": {
                    "answer_rate": 0.5,
                    "abstention_rate": 0.5,
                    "citation_pass_share": 1.0,
                    "unsupported_sentence_rate": 0.0,
                    "status_agreement": 0.5,
                    "mean_cost_usd": "0.00123456",
                    "mean_seconds": 12.345,
                },
                "b0": {
                    "answer_rate": 1.0,
                    "citation_and_abstention": (
                        "not defined: no citations, no abstention"
                    ),
                    "mean_cost_usd": "0.0001",
                    "mean_seconds": 2.0,
                },
            },
            "all": {
                "n": 2,
                "b0": {
                    "answer_f1": {"mean": 0.09, "ci": [0.06, 0.12], "n": 2},
                    "answer_rate": 1.0,
                },
            },
        },
    }


def test_rows_copy_values_and_mark_missing_and_not_defined() -> None:
    rows = rt._rows(_summary())

    assert rows[0] == [  # "all" sorts before "limited"
        "all",
        "2",
        "b0",
        "1.00",
        MISSING,
        "0.090 (0.060–0.120)",
        MISSING,
        MISSING,
        MISSING,
        MISSING,
        MISSING,
    ]
    evidence = [r for r in rows if r[2] == "evidence_first"][0]
    assert evidence[3:6] == ["0.50", "0.50", MISSING]
    assert evidence[9:] == ["0.0012", "12.3"]
    b0_limited = [r for r in rows if r[0] == "limited" and r[2] == "b0"][0]
    assert b0_limited[7] == MISSING  # unsupported sentences: not in the B0 summary


MISSING = rt.MISSING


def test_rendering_is_deterministic_and_reads_only_the_listed_runs(
    tmp_path: Path,
) -> None:
    for _, file, _ in rt.RUNS_TO_TABLE:
        target = tmp_path / file
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(_summary()), encoding="utf-8")

    first = rt.render(tmp_path)
    second = rt.render(tmp_path)

    assert first == second
    assert first.count("## ") == len(rt.RUNS_TO_TABLE)
    assert "Do not edit by hand" in first


def test_main_writes_the_table_file(tmp_path: Path) -> None:
    for _, file, _ in rt.RUNS_TO_TABLE:
        target = tmp_path / "runs" / file
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(_summary()), encoding="utf-8")

    assert (
        rt.main(["--runs", str(tmp_path / "runs"), "--out", str(tmp_path / "out")]) == 0
    )
    assert (tmp_path / "out" / "evidence_first.md").read_text(
        encoding="utf-8"
    ) == rt.render(tmp_path / "runs")
