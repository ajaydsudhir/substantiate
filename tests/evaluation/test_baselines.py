from decimal import Decimal
from pathlib import Path

from substantiate.domain.budget import Budget, Limits
from substantiate.evaluation.baselines import ClosedBookVariant
from substantiate.evaluation.dataset import GoldEvidence, Question
from substantiate.evaluation.runner import run_variant
from substantiate.llm.client import StructuredClient
from substantiate.llm.fake import ScriptedCompleter
from substantiate.llm.types import Tier

LIMITS = Limits(
    max_tokens=100_000, max_cost_usd=Decimal("10"), max_calls=100, max_seconds=600
)


def test_b0_prompt_contains_question_but_no_evidence(tmp_path: Path) -> None:
    question = Question(
        id="q1",
        dataset="fixture",
        text="How much memory does the GPU have?",
        gold_evidence=(GoldEvidence(source_id="doc-1", text="SECRET EVIDENCE TEXT"),),
        gold_answer="6 GB",
    )
    completer = ScriptedCompleter(['{"answer": "about 6 GB"}'])
    client = StructuredClient(
        completer=completer, models={Tier.STRONG: ("anthropic/m",)}
    )
    output = tmp_path / "b0.jsonl"

    summary = run_variant(
        ClosedBookVariant(client),
        [question],
        output=output,
        budget=Budget(limits=LIMITS),
        seed=0,
    )

    prompt = completer.calls[0].prompt
    assert "How much memory does the GPU have?" in prompt
    assert "SECRET EVIDENCE TEXT" not in prompt
    assert summary.answered == 1
    assert '"answer": "about 6 GB"' in output.read_text(encoding="utf-8")
