"""Baseline variants. B0 answers from the model's own knowledge, with no retrieval."""

from pydantic import BaseModel

from substantiate.domain.budget import Budget
from substantiate.evaluation.dataset import Question
from substantiate.evaluation.runner import VariantAnswer
from substantiate.llm.types import LLMClient, Tier

B0_PROMPT = """Answer the question from your own knowledge, in English and in at most
two sentences. If you are not sure, say so.
Question: {question}
Reply as JSON with one key, "answer"."""


class ClosedBookAnswer(BaseModel):
    answer: str


class ClosedBookVariant:
    """B0: no retrieval, no evidence in the prompt. The floor for RAG variants."""

    name = "B0"

    def __init__(self, client: LLMClient) -> None:
        self._client = client

    def answer(self, question: Question, *, budget: Budget) -> VariantAnswer:
        result = self._client.generate(
            prompt=B0_PROMPT.format(question=question.text),
            schema=ClosedBookAnswer,
            tier=Tier.STRONG,
            budget=budget,
        )
        return VariantAnswer(text=result.output.answer, budget=result.budget)
