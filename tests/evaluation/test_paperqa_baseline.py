import json
from decimal import Decimal

import pytest

from substantiate.domain.budget import Budget, BudgetExceeded, Limits
from substantiate.evaluation.dataset import Question
from substantiate.evaluation.paperqa_baseline import PaperQAReply, PaperQAVariant
from substantiate.evaluation.runner import run_variant

QUESTION = Question(id="qasper-1", dataset="qasper", text="Which dataset was used?")
MODEL = "anthropic/claude-haiku-5-5"
LIMITS = Limits(
    max_tokens=10_000,
    max_cost_usd=Decimal("1"),
    max_calls=10,
    max_seconds=600.0,
)


def test_pqa_charges_the_reported_cost_and_tokens() -> None:
    variant = PaperQAVariant(
        lambda q: PaperQAReply(
            text="QASPER", cost_usd=Decimal("0.02"), tokens=300, model=MODEL
        )
    )

    result = variant.answer(QUESTION, budget=Budget(limits=LIMITS))

    assert variant.name == "B-PQA"
    assert result.text == "QASPER"
    assert result.budget.spent.cost_usd == Decimal("0.02")
    assert result.budget.spent.tokens == 300
    assert result.budget.spent.calls == 1


def test_pqa_respects_the_shared_cost_cap() -> None:
    variant = PaperQAVariant(
        lambda q: PaperQAReply(text="x", cost_usd=Decimal("2"), tokens=1, model=MODEL)
    )

    with pytest.raises(BudgetExceeded):
        variant.answer(QUESTION, budget=Budget(limits=LIMITS))


def test_pqa_runs_under_the_runner_and_logs_cost_per_question(tmp_path) -> None:
    variant = PaperQAVariant(
        lambda q: PaperQAReply(
            text=f"answer to {q.id}", cost_usd=Decimal("0.01"), tokens=5, model=MODEL
        )
    )
    output = tmp_path / "pqa.jsonl"
    questions = [QUESTION, Question(id="qasper-2", dataset="qasper", text="Second?")]

    summary = run_variant(
        variant, questions, output=output, budget=Budget(limits=LIMITS), seed=0
    )

    records = [json.loads(line) for line in output.read_text().splitlines()]
    assert summary.answered == 2
    assert [r["variant"] for r in records] == ["B-PQA", "B-PQA"]
    assert [r["cost_usd"] for r in records] == ["0.01", "0.01"]


def test_pqa_reports_the_model_that_wrote_the_answer() -> None:
    variant = PaperQAVariant(
        lambda q: PaperQAReply(
            text="QASPER", cost_usd=Decimal("0.01"), tokens=1, model=MODEL
        )
    )

    assert variant.answer(QUESTION, budget=Budget(limits=LIMITS)).generator == MODEL
