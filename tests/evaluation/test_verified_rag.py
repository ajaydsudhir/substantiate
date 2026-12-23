import json
from decimal import Decimal
from uuid import UUID

from substantiate.domain.budget import Budget, Limits
from substantiate.domain.enums import AnswerStatus
from substantiate.evaluation.baselines import VerifiedRagVariant
from substantiate.evaluation.dataset import Question
from substantiate.llm.client import StructuredClient
from substantiate.llm.fake import ScriptedCompleter
from substantiate.llm.types import Tier
from substantiate.retrieval.filters import Filters
from substantiate.retrieval.interfaces import Hit
from substantiate.verification.answer import STATEMENTS

CHEAP = ("gemini/gemini-2.5-flash-lite",)
STRONG = ("anthropic/claude-haiku-5-5",)
EV_1 = UUID("00000000-0000-4000-8000-000000000011")
EV_2 = UUID("00000000-0000-4000-8000-000000000012")
QUESTION = Question(id="q1", dataset="t", text="Does tool X support JSON?")


class FixedRetriever:
    name = "fixed"

    def __init__(self, hits: list[Hit]) -> None:
        self._hits = hits

    def retrieve(self, query: str, filters: Filters, k: int) -> list[Hit]:
        return self._hits[:k]


def budget() -> Budget:
    return Budget(
        limits=Limits(
            max_tokens=500_000,
            max_cost_usd=Decimal("5"),
            max_calls=100,
            max_seconds=600.0,
        )
    )


def verdict(label: str) -> str:
    return json.dumps({"relationship_type": label, "explanation": "quote"})


def hits() -> list[Hit]:
    return [
        Hit(evidence_id=EV_1, content="Tool X supports JSON output.", score=0.9),
        Hit(evidence_id=EV_2, content="Tool X was sold in 2019.", score=0.5),
    ]


def client_for(completer: ScriptedCompleter) -> StructuredClient:
    return StructuredClient(
        completer=completer, models={Tier.CHEAP: CHEAP, Tier.STRONG: STRONG}
    )


def test_answer_is_drafted_only_from_supported_passages() -> None:
    completer = ScriptedCompleter(
        [
            verdict("supports"),
            verdict("does_not_address"),
            json.dumps({"answer": "Yes, it supports JSON output."}),
        ]
    )
    variant = VerifiedRagVariant(client_for(completer), FixedRetriever(hits()))

    answer = variant.answer(QUESTION, budget=budget())

    draft_prompt = completer.calls[-1].prompt
    assert "Tool X supports JSON output." in draft_prompt
    assert "sold in 2019" not in draft_prompt
    assert answer.text.startswith(STATEMENTS[AnswerStatus.STRONG])
    assert "Yes, it supports JSON output." in answer.text


def test_partial_support_gives_a_limited_status() -> None:
    completer = ScriptedCompleter(
        [
            verdict("partially_supports"),
            verdict("does_not_address"),
            json.dumps({"answer": "Partly."}),
        ]
    )
    variant = VerifiedRagVariant(client_for(completer), FixedRetriever(hits()))

    answer = variant.answer(QUESTION, budget=budget())

    assert answer.text.startswith(STATEMENTS[AnswerStatus.LIMITED])


def test_no_supported_passage_gives_none_and_no_strong_call() -> None:
    completer = ScriptedCompleter([verdict("does_not_address")] * 2)
    variant = VerifiedRagVariant(client_for(completer), FixedRetriever(hits()))

    answer = variant.answer(QUESTION, budget=budget())

    assert answer.text.startswith(STATEMENTS[AnswerStatus.NONE])
    assert all(call.model == CHEAP[0] for call in completer.calls)


def test_a_failed_verdict_drops_the_passage_without_failing_the_run() -> None:
    completer = ScriptedCompleter(
        ["bad", "bad", "bad", verdict("supports"), json.dumps({"answer": "Yes."})]
    )
    variant = VerifiedRagVariant(client_for(completer), FixedRetriever(hits()))

    answer = variant.answer(QUESTION, budget=budget())

    assert "Yes." in answer.text
    # The three malformed attempts are still charged to the run.
    assert answer.budget.spent.calls == 5
