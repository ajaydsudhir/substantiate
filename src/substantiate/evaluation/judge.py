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


def _refuse_same_provider(judge_model: str, generator_model: str) -> None:
    if provider_of(judge_model) == provider_of(generator_model):
        raise ValueError(
            f"judge model {judge_model} is from the generator's provider "
            f"({generator_model})"
        )


class AnswerJudge:
    def __init__(self, *, client: LLMClient) -> None:
        self._client = client

    def grade(
        self,
        *,
        question: str,
        gold_answer: str,
        answer: str,
        generator_model: str | None,
        budget: Budget,
    ) -> LLMResult[JudgeVerdict]:
        """`generator_model` is the model that wrote `answer`. None means no model
        wrote it (a dataset response), so there is no provider to avoid."""
        # Checked before the paid call. The judge client is pinned to JUDGE_MODEL.
        if generator_model is not None:
            _refuse_same_provider(JUDGE_MODEL, generator_model)
        result = self._client.generate(
            prompt=PROMPT.format(question=question, gold=gold_answer, answer=answer),
            schema=JudgeVerdict,
            tier=Tier.STRONG,
            budget=budget,
        )
        # Defence in depth: the model that actually answered must also differ.
        if generator_model is not None:
            _refuse_same_provider(result.model, generator_model)
        return result
