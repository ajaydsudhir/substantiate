from decimal import Decimal

from substantiate.domain.budget import Budget, Limits, Usage
from substantiate.domain.enums import AnswerStatus
from substantiate.evaluation.agent_bench import TimedVariant, split_budget, status_of
from substantiate.evaluation.dataset import Question
from substantiate.evaluation.runner import VariantAnswer
from substantiate.verification.answer import STATEMENTS

QUESTION = Question(id="q1", dataset="fixture", text="Does it?")


def test_split_budget_keeps_the_whole_cap_and_weights_answers_seventy_percent() -> None:
    answer, grade = split_budget(Decimal("2.00"))

    assert answer == Decimal("0.3500")  # 2.00 * 0.70 / 4
    assert grade == Decimal("0.1500")  # 2.00 * 0.30 / 4
    assert answer * 4 + grade * 4 <= Decimal("2.00")


def test_status_is_read_from_the_statement_the_answer_starts_with() -> None:
    for status in AnswerStatus:
        text = f"{STATEMENTS[status]}\n\nsome body"
        assert status_of(text) == status.value
    assert status_of("free text with no statement") == "unknown"


class _Inner:
    name = "B4"

    def answer(self, question: Question, *, budget: Budget) -> VariantAnswer:
        return VariantAnswer(
            text="x", budget=budget.charge(Usage(calls=1)), generator=None
        )


def test_timed_variant_records_seconds_per_question_and_keeps_the_answer() -> None:
    timed = TimedVariant(_Inner())
    budget = Budget(
        limits=Limits(
            max_tokens=100, max_cost_usd=Decimal("1"), max_calls=5, max_seconds=60.0
        )
    )

    result = timed.answer(QUESTION, budget=budget)

    assert timed.name == "B4"
    assert result.text == "x"
    assert result.budget.spent.calls == 1
    assert set(timed.seconds) == {"q1"}
    assert timed.seconds["q1"] >= 0.0
