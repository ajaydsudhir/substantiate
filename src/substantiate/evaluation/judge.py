"""Answer correctness judge: a fixed prompt, run on a model from another provider.

A judge from the same provider as the generator would grade its own style
favourably, so the judge refuses to run on a generator's provider (the model
actually used is checked on every call).
"""

from typing import Literal

from pydantic import BaseModel

from substantiate.domain.budget import Budget
from substantiate.llm.client import StructuredClient
from substantiate.llm.types import Completer, LLMClient, LLMResult, Tier

PROMPT_VERSION = "judge-v1"
# Pinned, not taken from the strong tier: that tier starts with the generator's
# provider (anthropic), which the judge refuses. Revisit with a judge tier (option B).
JUDGE_MODEL = "openai/gpt-6-luna"

PROMPT = """You grade one answer against a gold answer. Do not use outside knowledge.
Mark "correct" only if the answer states the gold answer's facts. A longer answer
that contains the gold facts is correct. Mark "incorrect" otherwise.

Question: {question}
Gold answer: {gold}
Answer to grade: {answer}

Reply as JSON with keys "label" ("correct" or "incorrect") and
"reason" (one sentence)."""


class JudgeVerdict(BaseModel):
    label: Literal["correct", "incorrect"]
    reason: str


def provider_of(model: str) -> str:
    provider, _, _ = model.partition("/")
    return provider


def pinned_judge_client(completer: Completer) -> StructuredClient:
    """Client for the judge only: every judge call goes to JUDGE_MODEL, no fallback."""
    return StructuredClient(completer=completer, models={Tier.STRONG: (JUDGE_MODEL,)})


class AnswerJudge:
    def __init__(self, *, client: LLMClient, generator_model: str) -> None:
        self._client = client
        self._generator_provider = provider_of(generator_model)

    def grade(
        self, *, question: str, gold_answer: str, answer: str, budget: Budget
    ) -> LLMResult[JudgeVerdict]:
        result = self._client.generate(
            prompt=PROMPT.format(question=question, gold=gold_answer, answer=answer),
            schema=JudgeVerdict,
            tier=Tier.STRONG,
            budget=budget,
        )
        if provider_of(result.model) == self._generator_provider:
            raise ValueError(
                f"judge model {result.model} is from the generator's provider"
            )
        return result
