from decimal import Decimal

import pytest

from substantiate.domain.budget import Budget, Limits
from substantiate.evaluation.judge import (
    JUDGE_MODEL,
    PROMPT_VERSION,
    AnswerJudge,
    pinned_judge_client,
)
from substantiate.llm.client import StructuredClient
from substantiate.llm.fake import ScriptedCompleter
from substantiate.llm.types import MalformedOutputError, Tier

BUDGET = Budget(
    limits=Limits(
        max_tokens=10_000, max_cost_usd=Decimal("1"), max_calls=10, max_seconds=600
    )
)
VERDICT = '{"label": "correct", "reason": "same fact"}'


def judge_with(model: str, *replies: str) -> tuple[AnswerJudge, ScriptedCompleter]:
    completer = ScriptedCompleter(list(replies) or [VERDICT])
    client = StructuredClient(completer=completer, models={Tier.STRONG: (model,)})
    return AnswerJudge(
        client=client, generator_model="anthropic/claude-haiku-5-5"
    ), completer


def test_judge_returns_verdict_and_sends_question_gold_and_answer() -> None:
    judge, completer = judge_with("openai/gpt-6-luna")

    result = judge.grade(
        question="How much memory?",
        gold_answer="6 GB",
        answer="6141 MiB",
        budget=BUDGET,
    )

    assert result.output.label == "correct"
    prompt = completer.calls[0].prompt
    assert "How much memory?" in prompt
    assert "Gold answer: 6 GB" in prompt
    assert "6141 MiB" in prompt
    assert PROMPT_VERSION == "judge-v1"


def test_judge_from_the_generator_provider_is_refused() -> None:
    judge, _ = judge_with("anthropic/claude-sonnet-5-5")

    with pytest.raises(ValueError, match="generator's provider"):
        judge.grade(question="q", gold_answer="g", answer="a", budget=BUDGET)


def test_malformed_verdict_is_not_accepted() -> None:
    bad = '{"label": "maybe", "reason": "x"}'
    judge, _ = judge_with("openai/gpt-6-luna", bad, bad, bad)

    with pytest.raises(MalformedOutputError):
        judge.grade(question="q", gold_answer="g", answer="a", budget=BUDGET)


def test_pinned_judge_client_always_calls_judge_model() -> None:
    completer = ScriptedCompleter([VERDICT])
    judge = AnswerJudge(
        client=pinned_judge_client(completer),
        generator_model="anthropic/claude-haiku-5-5",
    )

    result = judge.grade(question="q", gold_answer="g", answer="a", budget=BUDGET)

    assert result.model == JUDGE_MODEL
    assert completer.calls[0].model == JUDGE_MODEL
