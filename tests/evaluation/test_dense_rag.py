from decimal import Decimal
from pathlib import Path
from uuid import uuid4

import pytest

from substantiate.domain.budget import Budget, Limits
from substantiate.evaluation.baselines import RagVariant, rag_prompt
from substantiate.evaluation.dataset import GoldEvidence, Question
from substantiate.evaluation.runner import run_variant
from substantiate.llm.client import StructuredClient
from substantiate.llm.fake import ScriptedCompleter
from substantiate.llm.types import Tier
from substantiate.retrieval.filters import Filters
from substantiate.retrieval.interfaces import Hit

LIMITS = Limits(
    max_tokens=100_000, max_cost_usd=Decimal("10"), max_calls=100, max_seconds=600
)
QUESTION = Question(
    id="q1",
    dataset="fixture",
    text="What is the GPU memory?",
    gold_evidence=(GoldEvidence(source_id="doc-1", text="gold text"),),
    gold_answer="6 GB",
)


class RecordingRetriever:
    name = "dense"

    def __init__(self, hits: list[Hit]) -> None:
        self._hits = hits
        self.calls: list[tuple[str, Filters, int]] = []

    def retrieve(self, query: str, filters: Filters, k: int) -> list[Hit]:
        self.calls.append((query, filters, k))
        return self._hits[:k]


def _hit(text: str) -> Hit:
    return Hit(evidence_id=uuid4(), content=text, score=1.0)


def test_prompt_numbers_passages_in_rank_order() -> None:
    prompt = rag_prompt("Q?", [_hit("first passage"), _hit("second passage")])

    assert "[1] first passage" in prompt
    assert "[2] second passage" in prompt
    assert prompt.index("[1]") < prompt.index("[2]")
    assert "Question: Q?" in prompt


def test_prompt_says_so_when_no_passages_were_found() -> None:
    assert "(no passages were found)" in rag_prompt("Q?", [])


def test_b1_retrieves_k_passages_and_answers_from_them(tmp_path: Path) -> None:
    retriever = RecordingRetriever([_hit("The GPU has 6 GB of memory.")])
    completer = ScriptedCompleter(['{"answer": "6 GB"}'])
    client = StructuredClient(completer=completer, models={Tier.STRONG: ("p/m",)})
    variant = RagVariant(client, retriever, name="B1", k=3)

    summary = run_variant(
        variant,
        [QUESTION],
        output=tmp_path / "b1.jsonl",
        budget=Budget(limits=LIMITS),
        seed=0,
    )

    assert retriever.calls == [("What is the GPU memory?", Filters(), 3)]
    assert "The GPU has 6 GB of memory." in completer.calls[0].prompt
    assert "gold text" not in completer.calls[0].prompt  # gold never reaches the prompt
    assert summary.answered == 1
    assert '"answer": "6 GB"' in (tmp_path / "b1.jsonl").read_text(encoding="utf-8")


def test_b1_is_named_and_rejects_k_below_one() -> None:
    client = StructuredClient(
        completer=ScriptedCompleter([]), models={Tier.STRONG: ("p/m",)}
    )
    assert RagVariant(client, RecordingRetriever([]), name="B1").name == "B1"
    with pytest.raises(ValueError, match="k must be at least 1"):
        RagVariant(client, RecordingRetriever([]), name="B1", k=0)


def test_b2_answers_from_the_hybrid_top_k(tmp_path: Path) -> None:
    from substantiate.retrieval.hybrid import HybridConfig, HybridRetriever

    class Stage:
        name = "stage"

        def __init__(self, hits: list[Hit]) -> None:
            self._hits = hits

        def retrieve(self, query: str, filters: Filters, k: int) -> list[Hit]:
            return self._hits[:k]

    keyword_hit = _hit("keyword passage")
    dense_hit = _hit("dense passage")
    hybrid = HybridRetriever(
        config=HybridConfig(use_rerank=False),
        keyword=Stage([keyword_hit]),
        dense=Stage([dense_hit]),
    )
    completer = ScriptedCompleter(['{"answer": "from both"}'])
    client = StructuredClient(completer=completer, models={Tier.STRONG: ("p/m",)})

    summary = run_variant(
        RagVariant(client, hybrid, name="B2", k=2),
        [QUESTION],
        output=tmp_path / "b2.jsonl",
        budget=Budget(limits=LIMITS),
        seed=0,
    )

    prompt = completer.calls[0].prompt
    assert "keyword passage" in prompt
    assert "dense passage" in prompt
    assert summary.answered == 1
