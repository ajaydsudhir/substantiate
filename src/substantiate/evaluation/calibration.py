"""Judge calibration against human labels, from DataRobot's judge-eval set.

Source: huggingface.co/datasets/DataRobot-Research/judge-eval (MIT, 806 rows).
Columns used: question, answer (reference), response, "Human Passing" (1.0 or
0.0, from a 1 to 5 human score). The labels are human, but the card does not
describe the annotators, so the agreement figure is only as good as that label.
This set is a stand-in for the 50 hand-labelled answers in the plan. A seeded
subset of 50 is drawn, and the stand-in is named in the judge calibration notes.
"""

import argparse
import json
import random
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Any

import pyarrow.parquet as pq

from substantiate.domain.budget import Budget, Limits
from substantiate.evaluation.entailment import confusion_matrix, macro_f1
from substantiate.evaluation.judge import (
    JUDGE_MODEL,
    PROMPT_VERSION,
    AnswerJudge,
    pinned_judge_client,
)
from substantiate.llm.litellm_completer import LiteLLMCompleter
from substantiate.llm.retry import RetryingCompleter

LABELS = ("correct", "incorrect")


@dataclass(frozen=True)
class Item:
    question: str
    reference: str
    response: str
    human_correct: bool


@dataclass(frozen=True)
class Calibration:
    n: int
    agreement: float
    kappa: float
    macro_f1: float
    confusion: dict[str, dict[str, int]]


def load_items(folder: Path) -> list[Item]:
    """Read every parquet file under folder/data, skipping rows with no human label."""
    files = sorted((folder / "data").glob("*.parquet"))
    if not files:
        raise FileNotFoundError(f"no parquet files in {folder / 'data'}")
    rows: list[dict[str, Any]] = []
    for file in files:
        rows.extend(
            pq.read_table(
                file, columns=["question", "answer", "response", "Human Passing"]
            ).to_pylist()
        )
    return [
        Item(
            question=str(row["question"]),
            reference=str(row["answer"]),
            response=str(row["response"]),
            human_correct=float(row["Human Passing"]) >= 1.0,
        )
        for row in rows
        if row["Human Passing"] is not None
    ]


def select(items: Sequence[Item], *, size: int, seed: int) -> list[Item]:
    """Seeded subset, kept in source order. Same seed, same subset."""
    if size > len(items):
        raise ValueError(f"asked for {size} items but only {len(items)} are labelled")
    chosen = set(random.Random(seed).sample(range(len(items)), size))
    return [item for index, item in enumerate(items) if index in chosen]


def cohens_kappa(gold: Sequence[str], predicted: Sequence[str]) -> float:
    """Chance-corrected agreement. 1.0 is perfect; 0.0 is chance level."""
    if len(gold) != len(predicted) or not gold:
        raise ValueError("gold and predicted must be non-empty and the same length")
    n = len(gold)
    observed = sum(g == p for g, p in zip(gold, predicted, strict=True)) / n
    expected = sum(
        (gold.count(label) / n) * (predicted.count(label) / n) for label in LABELS
    )
    if expected == 1.0:
        return 1.0 if observed == 1.0 else 0.0
    return (observed - expected) / (1 - expected)


def calibrate(
    items: Sequence[Item],
    judge: AnswerJudge,
    *,
    budget: Budget,
) -> tuple[Calibration, Budget]:
    """Grade every item with the judge and compare with the human label."""
    gold: list[str] = []
    predicted: list[str] = []
    for item in items:
        # The dataset does not record which model wrote each response.
        result = judge.grade(
            question=item.question,
            gold_answer=item.reference,
            answer=item.response,
            generator_model=None,
            budget=budget,
        )
        budget = result.budget
        gold.append("correct" if item.human_correct else "incorrect")
        predicted.append(result.output.label)
    matrix = confusion_matrix(gold, predicted, LABELS)
    agreement = sum(g == p for g, p in zip(gold, predicted, strict=True)) / len(gold)
    return (
        Calibration(
            n=len(gold),
            agreement=agreement,
            kappa=cohens_kappa(gold, predicted),
            macro_f1=macro_f1(gold, predicted, LABELS),
            confusion=matrix,
        ),
        budget,
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Calibrate the judge on judge-eval.")
    parser.add_argument("--root", type=Path, default=Path("data/raw/judge-eval"))
    parser.add_argument("--size", type=int, default=50)
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument(
        "--out", type=Path, default=Path("data/runs/judge-calibration.json")
    )
    args = parser.parse_args(argv)

    items = select(load_items(args.root), size=args.size, seed=args.seed)
    judge = AnswerJudge(
        client=pinned_judge_client(RetryingCompleter(LiteLLMCompleter())),
    )
    budget = Budget(
        limits=Limits(
            max_tokens=200_000,
            max_cost_usd=Decimal("2"),
            max_calls=200,
            max_seconds=3600,
        )
    )
    result, budget = calibrate(items, judge, budget=budget)
    report = {
        "judge_model": JUDGE_MODEL,
        "judge_prompt": PROMPT_VERSION,
        "dataset": "DataRobot-Research/judge-eval (train split)",
        "n": result.n,
        "seed": args.seed,
        "agreement": result.agreement,
        "cohens_kappa": result.kappa,
        "macro_f1": result.macro_f1,
        "confusion": result.confusion,
        "cost_usd": str(budget.spent.cost_usd),
        "tokens": budget.spent.tokens,
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(
        json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
