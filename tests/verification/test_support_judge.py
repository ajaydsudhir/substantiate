from decimal import Decimal
from uuid import uuid4

import pytest

from substantiate.domain.budget import Budget, BudgetExceeded, Limits
from substantiate.llm.client import StructuredClient
from substantiate.llm.fake import ScriptedCompleter
from substantiate.llm.types import Tier
from substantiate.retrieval.interfaces import Hit
from substantiate.verification.relationship import SupportJudge

CHEAP = ("gemini/gemini-2.5-flash-lite",)
CLAIM = "The model reaches 91 percent accuracy on FinQA."
PASSAGE = "The model reaches 91.2 percent accuracy on FinQA."


def _budget(max_cost: str = "1") -> Budget:
    return Budget(
        limits=Limits(
            max_tokens=100_000,
            max_cost_usd=Decimal(max_cost),
            max_calls=50,
            max_seconds=600.0,
        )
    )


def _judge(replies: list[str]) -> tuple[SupportJudge, ScriptedCompleter]:
    completer = ScriptedCompleter(replies)
    client = StructuredClient(
        completer=completer, models={Tier.CHEAP: CHEAP}, max_attempts=1
    )
    return SupportJudge(client=client), completer


def _hit() -> Hit:
    return Hit(evidence_id=uuid4(), content=PASSAGE, score=0.9)


def test_only_a_full_support_verdict_counts_as_supporting() -> None:
    judge, _ = _judge(['{"relationship_type": "supports", "explanation": "quote"}'])

    ok, budget = judge.supports(CLAIM, _hit(), _budget())

    assert ok is True
    assert budget.spent.calls == 1


@pytest.mark.parametrize("label", ["partially_supports", "does_not_address"])
def test_other_verdicts_do_not_count(label: str) -> None:
    judge, _ = _judge([f'{{"relationship_type": "{label}", "explanation": "quote"}}'])

    ok, _ = judge.supports(CLAIM, _hit(), _budget())

    assert ok is False


def test_the_passage_is_sent_as_data_inside_the_evidence_tags() -> None:
    judge, completer = _judge(
        ['{"relationship_type": "supports", "explanation": "quote"}']
    )

    judge.supports(CLAIM, _hit(), _budget())

    prompt = completer.calls[0].prompt
    assert f"<evidence>{PASSAGE}</evidence>" in prompt
    assert f"<claim>{CLAIM}</claim>" in prompt


def test_a_malformed_reply_means_not_supporting_and_keeps_its_cost() -> None:
    judge, _ = _judge(["not json at all"])

    ok, budget = judge.supports(CLAIM, _hit(), _budget())

    assert ok is False  # the worker then searches live, so nothing is lost
    assert budget.spent.calls == 1  # the malformed reply was still billed


def test_a_budget_breach_is_not_turned_into_a_no() -> None:
    judge, _ = _judge(['{"relationship_type": "supports", "explanation": "quote"}'])

    with pytest.raises(BudgetExceeded):
        judge.supports(CLAIM, _hit(), _budget(max_cost="0.0001"))
