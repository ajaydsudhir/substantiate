"""Baseline variants. B0 answers from the model's own knowledge, with no retrieval."""

from collections.abc import Sequence

from pydantic import BaseModel

from substantiate.domain.budget import Budget
from substantiate.evaluation.dataset import Question
from substantiate.evaluation.runner import VariantAnswer
from substantiate.llm.types import LLMClient, Tier
from substantiate.retrieval.filters import Filters
from substantiate.retrieval.interfaces import Hit, Retriever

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


RAG_PROMPT = """Answer the question using only the numbered passages. If they do not
contain the answer, say so. Do not use outside knowledge.

Passages:
{passages}

Question: {question}
Reply as JSON with one key, "answer"."""

NO_PASSAGES = "(no passages were found)"


class RagAnswer(BaseModel):
    answer: str


def rag_prompt(question: str, hits: Sequence[Hit]) -> str:
    """Numbered passages in rank order, then the question."""
    passages = "\n".join(
        f"[{number}] {hit.content}" for number, hit in enumerate(hits, start=1)
    )
    return RAG_PROMPT.format(passages=passages or NO_PASSAGES, question=question)


def _answer_with_passages(
    client: LLMClient, question: Question, hits: Sequence[Hit], budget: Budget
) -> VariantAnswer:
    result = client.generate(
        prompt=rag_prompt(question.text, hits),
        schema=RagAnswer,
        tier=Tier.STRONG,
        budget=budget,
    )
    return VariantAnswer(text=result.output.answer, budget=result.budget)


class RagVariant:
    """Answer from the top k passages that a retriever returns, with no tuning.

    B1 passes the dense retriever; B2 passes the hybrid retriever. The variant
    does not know which one it has.
    """

    def __init__(
        self, client: LLMClient, retriever: Retriever, *, name: str, k: int = 5
    ) -> None:
        if k < 1:
            raise ValueError("k must be at least 1")
        self.name = name
        self._client = client
        self._retriever = retriever
        self._k = k

    def answer(self, question: Question, *, budget: Budget) -> VariantAnswer:
        hits = self._retriever.retrieve(question.text, Filters(), self._k)
        return _answer_with_passages(self._client, question, hits, budget)
