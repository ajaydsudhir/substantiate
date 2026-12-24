"""Reproducibility: rerun an experiment from the reply cache and compare its metrics.

The first run records every model reply to a cache directory. The second run
uses only that cache, with the provider refused. The metrics and the output file
must match exactly. Nothing here calls a model or the network.
"""

import json
from collections.abc import Sequence
from decimal import Decimal
from pathlib import Path

from pydantic import BaseModel

from substantiate.domain.budget import Budget, Limits, Usage
from substantiate.evaluation.baselines import ClosedBookVariant
from substantiate.evaluation.dataset import Question
from substantiate.evaluation.runner import run_variant
from substantiate.llm.client import StructuredClient
from substantiate.llm.replay import RecordReplayCompleter
from substantiate.llm.types import Completer, RawCompletion, Tier

MODEL = "fake/strong"
GOLD_QUESTION = {
    "q1": "What is the capital of France?",
    "q2": "What is the capital of Germany?",
    "q3": "What is the capital of Italy?",
    "q4": "What is the capital of Spain?",
}
GOLD = {"q1": "Paris", "q2": "Berlin", "q3": "Rome", "q4": "Madrid"}
ANSWERS = {"q1": "Paris", "q2": "Bonn", "q3": "Rome", "q4": "Lisbon"}


class Provider:
    """Stands in for the paid API: answers from a table and counts its calls."""

    def __init__(self) -> None:
        self.calls = 0

    def complete(
        self,
        *,
        model: str,
        prompt: str,
        schema: type[BaseModel],
        max_output_tokens: int,
        images: Sequence[bytes] = (),
    ) -> RawCompletion:
        self.calls += 1
        for qid, text in ANSWERS.items():
            if f"Question: {GOLD_QUESTION[qid]}" in prompt:
                body = json.dumps({"answer": text})
                return RawCompletion(
                    text=body,
                    usage=Usage(tokens=50, cost_usd=Decimal("0.001"), calls=1),
                )
        raise AssertionError("unexpected prompt")


class NoNetwork:
    """Replay must never reach the provider. Any call here fails the test."""

    def complete(self, **_: object) -> RawCompletion:
        raise AssertionError("replay called the provider")


def questions() -> list[Question]:
    return [
        Question(id=qid, dataset="fixture", text=text, gold_answer=GOLD[qid])
        for qid, text in GOLD_QUESTION.items()
    ]


def budget() -> Budget:
    return Budget(
        limits=Limits(
            max_tokens=100_000,
            max_cost_usd=Decimal("5"),
            max_calls=500,
            max_seconds=600.0,
        )
    )


def variant(completer: Completer) -> ClosedBookVariant:
    client = StructuredClient(completer=completer, models={Tier.STRONG: (MODEL,)})
    return ClosedBookVariant(client)


def metrics(output: Path) -> dict[str, object]:
    rows = [json.loads(line) for line in output.read_text("utf-8").splitlines()]
    gold = dict(GOLD)
    correct = sum(1 for r in rows if r["answer"] == gold[r["question_id"]])
    return {
        "answered": len(rows),
        "exact_match": correct,
        "cost_usd": str(sum(Decimal(r["cost_usd"]) for r in rows)),
        "tokens": sum(int(r["tokens"]) for r in rows),
    }


def test_replay_from_cache_reproduces_metrics_and_bytes(tmp_path: Path) -> None:
    cache = tmp_path / "cache"
    recorded_provider = Provider()
    recorded_out = tmp_path / "run1.jsonl"
    run_variant(
        variant(RecordReplayCompleter(inner=recorded_provider, directory=cache)),
        questions(),
        output=recorded_out,
        budget=budget(),
        seed=1,
    )

    replay_out = tmp_path / "run2.jsonl"
    run_variant(
        variant(
            RecordReplayCompleter(inner=NoNetwork(), directory=cache, replay_only=True)
        ),
        questions(),
        output=replay_out,
        budget=budget(),
        seed=1,
    )

    assert recorded_provider.calls == 4
    assert metrics(replay_out) == metrics(recorded_out)
    assert replay_out.read_bytes() == recorded_out.read_bytes()


def test_metrics_are_the_expected_values(tmp_path: Path) -> None:
    out = tmp_path / "run.jsonl"
    run_variant(
        variant(RecordReplayCompleter(inner=Provider(), directory=tmp_path / "c")),
        questions(),
        output=out,
        budget=budget(),
        seed=1,
    )

    assert metrics(out) == {
        "answered": 4,
        "exact_match": 2,
        "cost_usd": "0.004",
        "tokens": 200,
    }
