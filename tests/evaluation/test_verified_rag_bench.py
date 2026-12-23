import json
from decimal import Decimal
from pathlib import Path
from uuid import UUID

from substantiate.domain.budget import Budget, Limits
from substantiate.evaluation.baselines import RagVariant
from substantiate.evaluation.dataset import Question
from substantiate.evaluation.verified_rag_bench import (
    _entail,
    _latest_by_question,
    _metrics,
    _Recorded,
)
from substantiate.llm.client import StructuredClient
from substantiate.llm.fake import ScriptedCompleter
from substantiate.llm.types import Tier
from substantiate.retrieval.filters import Filters
from substantiate.retrieval.interfaces import Hit

CHEAP = ("gemini/gemini-2.5-flash-lite",)
STRONG = ("anthropic/claude-haiku-5-5",)
EV_1 = UUID("00000000-0000-4000-8000-000000000021")
EV_2 = UUID("00000000-0000-4000-8000-000000000022")
Q1 = Question(id="q1", dataset="t", text="Does tool X support JSON?")
Q2 = Question(id="q2", dataset="t", text="Who wrote Y?")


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


def client_for(completer: ScriptedCompleter) -> StructuredClient:
    return StructuredClient(
        completer=completer, models={Tier.CHEAP: CHEAP, Tier.STRONG: STRONG}
    )


def verdict(label: str) -> str:
    return json.dumps({"relationship_type": label, "explanation": "quote"})


def test_recorder_writes_passages_with_page_keys_and_body(tmp_path: Path) -> None:
    completer = ScriptedCompleter([json.dumps({"answer": "Yes, it does."})])
    hits = [
        Hit(evidence_id=EV_1, content="Tool X supports JSON.", score=0.9),
        Hit(evidence_id=EV_2, content="Unrelated.", score=0.1),
    ]
    inner = RagVariant(client_for(completer), FixedRetriever(hits), name="B2", k=2)
    path = tmp_path / "passages.jsonl"
    recorded = _Recorded(inner, key_of={EV_1: "doc|3"}, path=path)

    answer = recorded.answer(Q1, budget=budget())

    row = _latest_by_question(path)["q1"]
    assert row["body"] == "Yes, it does."
    assert answer.text == "Yes, it does."
    assert [p["page"] for p in row["passages"]] == ["doc|3", "other"]
    assert row["passages"][0]["content"] == "Tool X supports JSON."


def test_entailment_checks_each_passage_once_across_resumes(tmp_path: Path) -> None:
    passages = {
        "q1": {
            "question_id": "q1",
            "body": "Tool X supports JSON.",
            "passages": [
                {"id": str(EV_1), "content": "Tool X supports JSON.", "page": "a|1"},
                {"id": str(EV_2), "content": "Unrelated.", "page": "a|2"},
            ],
        }
    }
    path = tmp_path / "entailment.jsonl"
    first = ScriptedCompleter([verdict("supports"), verdict("does_not_address")])
    _entail([Q1], passages, client=client_for(first), budget=budget(), path=path)

    second = ScriptedCompleter([])
    _entail([Q1], passages, client=client_for(second), budget=budget(), path=path)

    rows = [json.loads(line) for line in path.read_text().splitlines()]
    assert [r["status"] for r in rows] == ["supported", "insufficient"]
    assert second.calls == []  # resume asks nothing again


def test_metrics_count_citations_and_both_strictness_readings() -> None:
    passages = {
        "q1": {
            "question_id": "q1",
            "body": "An answer.",
            "passages": [
                {"id": str(EV_1), "content": "a", "page": "doc|1"},
                {"id": str(EV_2), "content": "b", "page": "doc|9"},
            ],
        }
    }
    entailment = [
        {"question_id": "q1", "passage_id": str(EV_1), "status": "supported"},
        {"question_id": "q1", "passage_id": str(EV_2), "status": "partially_supported"},
        {"question_id": "q1", "passage_id": "x", "status": "failed"},
    ]

    metrics = _metrics(
        [Q1, Q2],
        verdicts={"q1": "correct"},
        passages=passages,
        entailment=entailment,
        gold={"q1": {"doc|1"}},
        seed=1,
    )

    assert metrics["answered"] == 1
    assert metrics["abstained"] == 1
    assert metrics["citation_precision"]["mean"] == 0.5
    # Failed checks are not in the denominator, so strict = 1 of 2 not supported.
    assert metrics["unsupported_strict"]["mean"] == 0.5
    assert metrics["unsupported_lenient"]["mean"] == 0.0
    assert metrics["answer_with_supporting_passage_strict"]["mean"] == 1.0
    assert metrics["entailment_failed"] == 1
    assert metrics["accuracy"]["mean"] == 1.0
