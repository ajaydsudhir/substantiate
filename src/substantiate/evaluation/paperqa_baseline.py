"""B-PQA: PaperQA2 as a reference variant behind the runner's Variant interface.

PaperQA2 runs in its own environment (spikes/paperqa2). This module never imports it.
The caller passes `ask`, which asks PaperQA2 one question and returns the answer and
the cost it reports. The cost is charged to the same Budget as every other variant,
so the cap is shared, and the runner logs it per question.
"""

from collections.abc import Callable
from dataclasses import dataclass
from decimal import Decimal

from substantiate.domain.budget import Budget, Usage
from substantiate.evaluation.dataset import Question
from substantiate.evaluation.runner import VariantAnswer


@dataclass(frozen=True)
class PaperQAReply:
    text: str
    cost_usd: Decimal
    tokens: int
    model: str  # the model PaperQA2 answered with, for the judge's provider check


class PaperQAVariant:
    name = "B-PQA"

    def __init__(self, ask: Callable[[Question], PaperQAReply]) -> None:
        self._ask = ask

    def answer(self, question: Question, *, budget: Budget) -> VariantAnswer:
        reply = self._ask(question)
        # One charge per question: PaperQA2 runs its own agent loop, so its internal
        # calls are counted by the cost and tokens it reports, not as separate calls.
        usage = Usage(tokens=reply.tokens, cost_usd=reply.cost_usd, calls=1)
        return VariantAnswer(
            text=reply.text, budget=budget.charge(usage), generator=reply.model
        )
