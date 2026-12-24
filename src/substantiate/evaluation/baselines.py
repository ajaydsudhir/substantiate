"""Baseline variants. B0 answers from the model's own knowledge, with no retrieval."""

from collections.abc import Sequence
from uuid import NAMESPACE_URL, UUID, uuid5

from pydantic import BaseModel

from substantiate.domain.budget import Budget
from substantiate.domain.claims import Claim
from substantiate.domain.enums import (
    AnswerStatus,
    Modality,
    VerificationStatus,
)
from substantiate.domain.evidence import Evidence, content_hash
from substantiate.evaluation.dataset import Question
from substantiate.evaluation.runner import VariantAnswer
from substantiate.llm.types import LLMClient, Tier
from substantiate.retrieval.filters import Filters
from substantiate.retrieval.interfaces import Hit, Retriever
from substantiate.verification.answer import compose
from substantiate.verification.relationship import VerificationFailed, verify_pair

_SUPPORTING = frozenset(
    {VerificationStatus.SUPPORTED, VerificationStatus.PARTIALLY_SUPPORTED}
)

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
        return VariantAnswer(
            text=result.output.answer, budget=result.budget, generator=result.model
        )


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


def evidence_from_passage(evidence_id: UUID, content: str) -> Evidence:
    """A retrieved passage as Evidence. The verifier reads only the id and content,
    so a derived source id stands in for the real source."""
    return Evidence(
        id=evidence_id,
        source_id=uuid5(NAMESPACE_URL, f"passage/{evidence_id}/source"),
        content=content,
        modality=Modality.TEXT,
        extraction_method="retrieval-passage",
        content_hash=content_hash(content),
    )


def _answer_with_passages(
    client: LLMClient, question: Question, hits: Sequence[Hit], budget: Budget
) -> VariantAnswer:
    result = client.generate(
        prompt=rag_prompt(question.text, hits),
        schema=RagAnswer,
        tier=Tier.STRONG,
        budget=budget,
    )
    return VariantAnswer(
        text=result.output.answer, budget=result.budget, generator=result.model
    )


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
        # Read by the bench after each answer: passages given, and the body.
        self.last_passages: tuple[Hit, ...] = ()
        self.last_body = ""

    def answer(self, question: Question, *, budget: Budget) -> VariantAnswer:
        hits = self._retriever.retrieve(question.text, Filters(), self._k)
        self.last_passages = tuple(hits)
        answer = _answer_with_passages(self._client, question, hits, budget)
        self.last_body = answer.text
        return answer


class VerifiedRagVariant:
    """B3: hybrid retrieval, a verdict per passage, then a supported-only answer.

    Each retrieved passage is verified against the whole question as the claim.
    Decomposition is not used here; B4 and later decompose (plan commit 156).
    A passage counts only if its verdict is supported or partially supported.
    The answer is drafted from those passages and composed under a status:
    strong if every kept passage fully supports, limited otherwise, and `none`
    with no body when no passage is supported. The verifier model is the cheap
    tier, so the B3 result names it (see docs/results/verification.md).
    """

    name = "B3"

    def __init__(self, client: LLMClient, retriever: Retriever, *, k: int = 5) -> None:
        if k < 1:
            raise ValueError("k must be at least 1")
        self._client = client
        self._retriever = retriever
        self._k = k
        # Read by the bench after each answer: the passages kept, and the body.
        self.last_passages: tuple[Hit, ...] = ()
        self.last_body = ""

    def answer(self, question: Question, *, budget: Budget) -> VariantAnswer:
        self.last_passages = ()
        self.last_body = ""
        hits = self._retriever.retrieve(question.text, Filters(), self._k)
        claim = Claim(
            id=uuid5(NAMESPACE_URL, f"b3/{question.id}/claim"),
            investigation_id=uuid5(NAMESPACE_URL, f"b3/{question.id}"),
            text=question.text,
            claim_type="question",
        )
        kept: list[Hit] = []
        statuses: list[VerificationStatus] = []
        for hit in hits:
            evidence = evidence_from_passage(hit.evidence_id, hit.content)
            try:
                relationship, budget = verify_pair(
                    claim, evidence, client=self._client, budget=budget
                )
            except VerificationFailed as failed:
                budget = failed.budget  # a failed verdict drops the passage
                continue
            if relationship.verification_status in _SUPPORTING:
                kept.append(hit)
                statuses.append(relationship.verification_status)

        if not kept:
            return VariantAnswer(
                text=compose(
                    AnswerStatus.NONE,
                    None,
                    gaps=("no retrieved passage supports the question",),
                ),
                budget=budget,
                generator=None,
            )
        drafted = _answer_with_passages(self._client, question, kept, budget)
        self.last_passages = tuple(kept)
        self.last_body = drafted.text
        all_full = all(s is VerificationStatus.SUPPORTED for s in statuses)
        status = AnswerStatus.STRONG if all_full else AnswerStatus.LIMITED
        return VariantAnswer(
            text=compose(status, drafted.text, gaps=()),
            budget=drafted.budget,
            generator=drafted.generator,
        )
