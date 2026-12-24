from decimal import Decimal
from pathlib import Path

import pytest

from substantiate.domain.budget import Budget, Limits, Usage
from substantiate.evaluation.dataset import Question
from substantiate.evaluation.runner import (
    VariantAnswer,
    run_variant,
    sample_questions,
)

LIMITS = Limits(
    max_tokens=10_000, max_cost_usd=Decimal("1"), max_calls=100, max_seconds=600
)


def questions(count: int) -> list[Question]:
    return [
        Question(id=f"q{i}", dataset="fixture", text=f"question {i}")
        for i in range(count)
    ]


class EchoVariant:
    name = "echo"

    def __init__(self) -> None:
        self.calls = 0

    def answer(self, question: Question, *, budget: Budget) -> VariantAnswer:
        self.calls += 1
        charged = budget.charge(Usage(tokens=7, cost_usd=Decimal("0.01"), calls=1))
        return VariantAnswer(
            text=f"answer to {question.id}", budget=charged, generator=None
        )


def fresh_budget() -> Budget:
    return Budget(limits=LIMITS)


def test_each_question_gets_one_line_with_cost_and_tokens(tmp_path: Path) -> None:
    output = tmp_path / "run.jsonl"

    summary = run_variant(
        EchoVariant(), questions(2), output=output, budget=fresh_budget(), seed=0
    )

    lines = output.read_text(encoding="utf-8").splitlines()
    assert summary.answered == 2
    assert '"cost_usd": "0.01"' in lines[0]
    assert '"tokens": 7' in lines[0]


def test_rerun_with_same_inputs_writes_identical_bytes(tmp_path: Path) -> None:
    first, second = tmp_path / "a.jsonl", tmp_path / "b.jsonl"

    run_variant(
        EchoVariant(), questions(3), output=first, budget=fresh_budget(), seed=5
    )
    run_variant(
        EchoVariant(), questions(3), output=second, budget=fresh_budget(), seed=5
    )

    assert first.read_bytes() == second.read_bytes()


def test_resume_skips_questions_already_written(tmp_path: Path) -> None:
    output = tmp_path / "run.jsonl"
    run_variant(
        EchoVariant(), questions(2), output=output, budget=fresh_budget(), seed=0
    )
    variant = EchoVariant()

    summary = run_variant(
        variant, questions(4), output=output, budget=fresh_budget(), seed=0
    )

    assert summary.skipped == 2
    assert variant.calls == 2
    assert len(output.read_text(encoding="utf-8").splitlines()) == 4


def test_truncated_last_line_is_redone(tmp_path: Path) -> None:
    output = tmp_path / "run.jsonl"
    output.write_text(
        '{"question_id": "q0", "variant": "echo"}\n{"question_id": "q1", "va',
        encoding="utf-8",
    )
    variant = EchoVariant()

    run_variant(variant, questions(2), output=output, budget=fresh_budget(), seed=0)

    assert variant.calls == 1  # q1 was cut off, so only q1 is answered again


def test_budget_breach_stops_the_run_and_keeps_output(tmp_path: Path) -> None:
    output = tmp_path / "run.jsonl"
    tight = Budget(
        limits=Limits(
            max_tokens=10_000,
            max_cost_usd=Decimal("0.015"),
            max_calls=100,
            max_seconds=600,
        )
    )

    summary = run_variant(
        EchoVariant(), questions(3), output=output, budget=tight, seed=0
    )

    assert summary.answered == 1
    assert summary.stopped_reason is not None
    assert "cost_usd" in summary.stopped_reason


def test_sample_questions_is_seeded_and_keeps_order() -> None:
    pool = questions(20)

    first = sample_questions(pool, 5, seed=7)
    again = sample_questions(pool, 5, seed=7)
    other = sample_questions(pool, 5, seed=8)

    assert [q.id for q in first] == [q.id for q in again]
    assert [q.id for q in first] == sorted(
        (q.id for q in first), key=lambda i: int(i[1:])
    )
    assert [q.id for q in first] != [q.id for q in other]


@pytest.mark.parametrize("size", [0, 25])
def test_sample_size_edges(size: int) -> None:
    pool = questions(20)

    assert len(sample_questions(pool, size, seed=0)) == min(size, 20)
