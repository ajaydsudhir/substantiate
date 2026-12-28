import json
from decimal import Decimal
from pathlib import Path

import pytest

from substantiate.domain.budget import Budget, Usage
from substantiate.evaluation import full_run
from substantiate.evaluation.dataset import Question
from substantiate.evaluation.runner import VariantAnswer

PER_ANSWER = Decimal("0.01")


def questions(prefix: str, count: int) -> list[Question]:
    return [
        Question(id=f"{prefix}{n}", dataset=prefix, text=f"Q{n}?") for n in range(count)
    ]


class Fake:
    """Answers every question, charging PER_ANSWER. `crash_after` simulates a kill."""

    def __init__(self, name: str, crash_after: int | None = None) -> None:
        self.name = name
        self._crash_after = crash_after
        self._answered = 0

    def answer(self, question: Question, *, budget: Budget) -> VariantAnswer:
        if self._crash_after is not None and self._answered == self._crash_after:
            raise RuntimeError("simulated kill")
        self._answered += 1
        charged = budget.charge(Usage(calls=1, cost_usd=PER_ANSWER))
        return VariantAnswer(
            text=f"answer to {question.id}", budget=charged, generator=None
        )


def read_lines(path: Path) -> list[dict[str, object]]:
    return [json.loads(line) for line in path.read_text("utf-8").splitlines()]


def plan() -> dict[str, list[Question]]:
    return {"alpha": questions("a", 3), "beta": questions("b", 2)}


def test_each_pair_writes_its_own_file_and_a_summary(tmp_path: Path) -> None:
    results = full_run.run_full(
        questions=plan(),
        variants={"B0": Fake("B0")},
        out_dir=tmp_path,
        cap_usd=Decimal("10"),
        seed=1,
    )

    assert [(r.dataset, r.variant, r.answered) for r in results] == [
        ("alpha", "B0", 3),
        ("beta", "B0", 2),
    ]
    assert len(read_lines(tmp_path / "alpha.B0.jsonl")) == 3
    summary = json.loads((tmp_path / full_run.SUMMARY).read_text("utf-8"))
    assert summary["spent_usd"] == "0.05"
    assert (
        "generated_at" not in summary
    )  # no timestamps: the same inputs, the same bytes


def test_killed_run_resumes_and_matches_an_uninterrupted_run(tmp_path: Path) -> None:
    clean = tmp_path / "clean"
    full_run.run_full(
        questions=plan(),
        variants={"B0": Fake("B0")},
        out_dir=clean,
        cap_usd=Decimal("10"),
        seed=1,
    )
    resumed = tmp_path / "resumed"
    with pytest.raises(RuntimeError, match="simulated kill"):
        full_run.run_full(
            questions=plan(),
            variants={"B0": Fake("B0", crash_after=1)},
            out_dir=resumed,
            cap_usd=Decimal("10"),
            seed=1,
        )

    full_run.run_full(
        questions=plan(),
        variants={"B0": Fake("B0")},
        out_dir=resumed,
        cap_usd=Decimal("10"),
        seed=1,
    )

    assert (resumed / "alpha.B0.jsonl").read_bytes() == (
        clean / "alpha.B0.jsonl"
    ).read_bytes()
    assert (resumed / "beta.B0.jsonl").read_bytes() == (
        clean / "beta.B0.jsonl"
    ).read_bytes()


def test_global_cap_holds_across_a_restart(tmp_path: Path) -> None:
    first = full_run.run_full(
        questions=plan(),
        variants={"B0": Fake("B0")},
        out_dir=tmp_path,
        cap_usd=Decimal("0.03"),
        seed=1,
    )

    assert first[0].answered == 3  # exactly the cap
    assert first[1].stopped == "cap reached"
    assert full_run.spent_so_far(tmp_path) <= Decimal("0.03")

    second = full_run.run_full(
        questions=plan(),
        variants={"B0": Fake("B0")},
        out_dir=tmp_path,
        cap_usd=Decimal("0.03"),
        seed=1,
    )

    assert second[0].answered == 0
    assert second[0].stopped == "cap reached"  # nothing left, so the pair did not start
    assert len(read_lines(tmp_path / "alpha.B0.jsonl")) == 3
    assert full_run.spent_so_far(tmp_path) <= Decimal("0.03")


def test_cap_must_be_positive(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="positive"):
        full_run.run_full(
            questions=plan(),
            variants={"B0": Fake("B0")},
            out_dir=tmp_path,
            cap_usd=Decimal("0"),
            seed=1,
        )


def test_dry_run_calls_no_model(capsys: pytest.CaptureFixture[str]) -> None:
    assert full_run.main(["--dry-run", "--datasets", "wikicontradict"]) == 0
    out = capsys.readouterr().out
    assert "no model call made" in out
    assert "wikicontradict: " in out


def test_unavailable_dataset_is_reported_not_fatal(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(full_run, "GAPSET_ITEMS", tmp_path / "missing.jsonl")
    assert full_run.main(["--dry-run", "--datasets", "gapset"]) == 0
    assert "gapset: not available" in capsys.readouterr().out


def test_unknown_dataset_is_rejected() -> None:
    with pytest.raises(SystemExit):
        full_run.main(["--dry-run", "--datasets", "nope"])


def test_variants_other_than_b0_are_not_wired() -> None:
    with pytest.raises(SystemExit, match="need corpora"):
        full_run._live_variants(["B5"])
