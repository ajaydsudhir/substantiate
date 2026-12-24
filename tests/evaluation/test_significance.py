import json
from pathlib import Path

import pytest

from substantiate.evaluation import significance as sig


def write_verdicts(path: Path, labels: dict[str, str]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    rows = [{"question_id": q, "label": label} for q, label in labels.items()]
    path.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
    return path


def scores(name: str, labels: dict[str, str]) -> sig.Scores:
    return sig.Scores(
        name, {q: 1.0 if v == "correct" else 0.0 for q, v in labels.items()}
    )


def test_read_scores_maps_correct_to_one(tmp_path: Path) -> None:
    path = write_verdicts(tmp_path / "v.jsonl", {"1": "correct", "2": "incorrect"})

    data = sig.read_scores("A", path)

    assert data.by_question == {"1": 1.0, "2": 0.0}


def test_duplicate_question_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "v.jsonl"
    path.write_text(
        '{"question_id": "1", "label": "correct"}\n'
        '{"question_id": "1", "label": "incorrect"}\n',
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="appears twice"):
        sig.read_scores("A", path)


def test_identical_systems_have_zero_difference_and_no_detectable_gap() -> None:
    labels = {str(n): "correct" if n % 2 else "incorrect" for n in range(40)}
    result = sig.compare(scores("A", labels), scores("B", labels))

    assert result.n == 40
    assert result.difference.mean == 0
    assert not result.detectable


def test_clear_gap_is_detectable() -> None:
    a = {str(n): "correct" for n in range(60)}
    b = {str(n): "incorrect" for n in range(60)}

    result = sig.compare(scores("A", a), scores("B", b))

    assert result.difference.mean == 1.0
    assert result.detectable


def test_unpaired_runs_are_refused() -> None:
    a = {"1": "correct", "2": "correct"}
    b = {"1": "correct", "3": "correct"}

    with pytest.raises(ValueError, match="different questions"):
        sig.compare(scores("A", a), scores("B", b))


def test_report_reads_the_given_files(tmp_path: Path) -> None:
    dev100 = {
        "B0": write_verdicts(tmp_path / "b0.jsonl", {"1": "correct", "2": "incorrect"}),
        "B2": write_verdicts(tmp_path / "b2.jsonl", {"1": "correct", "2": "correct"}),
        "B3": write_verdicts(tmp_path / "b3.jsonl", {"1": "correct", "2": "correct"}),
    }
    dev10 = {
        name: write_verdicts(tmp_path / f"{name}.jsonl", {"1": "correct"})
        for name in ("B3", "B4", "B5", "B6")
    }

    sensitivity = {
        "B2": write_verdicts(tmp_path / "s2.jsonl", {"1": "correct", "2": "correct"}),
        "B3 (Haiku verifier)": write_verdicts(
            tmp_path / "s3.jsonl", {"1": "correct", "2": "incorrect"}
        ),
    }

    report = sig.build_report(dev100, dev10, sensitivity)

    assert "| B2 minus B0 | 2 |" in report
    assert "| B4 minus B3 | 1 |" in report
    assert "| B3 (Haiku verifier) minus B2 | 2 |" in report
    assert "does not mean the variants are equal" in report
