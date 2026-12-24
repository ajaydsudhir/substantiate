"""Run one variant over a list of questions, writing one JSON line per question.

Resume: questions already in the output file are skipped, so a killed run
continues where it stopped. A line cut off by a crash is ignored and redone.
Output has no timestamps, so the same configuration gives the same bytes.
Budget: the run stops when a limit is crossed; the output so far is kept.
"""

import json
import random
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from substantiate.domain.budget import Budget, BudgetExceeded
from substantiate.evaluation.dataset import Question
from substantiate.jsonl import start_fresh_line


@dataclass(frozen=True)
class VariantAnswer:
    text: str
    budget: Budget
    # Model that wrote the text. None when no model did (composed from code).
    generator: str | None


class Variant(Protocol):
    name: str

    def answer(self, question: Question, *, budget: Budget) -> VariantAnswer: ...


@dataclass(frozen=True)
class RunSummary:
    answered: int
    skipped: int
    stopped_reason: str | None


def sample_questions(
    questions: Sequence[Question], size: int, seed: int
) -> list[Question]:
    """A seeded subset, kept in the original order. Same seed, same subset."""
    if size >= len(questions):
        return list(questions)
    chosen = set(random.Random(seed).sample(range(len(questions)), size))
    return [question for index, question in enumerate(questions) if index in chosen]


def aborted_spend_path(output: Path) -> Path:
    """Where a call that the budget stopped records its cost: beside the output.

    The output file holds only finished answers, so the resume check ignores this
    file. Its costs still count toward the budget on a rerun.
    """
    return output.with_name(output.name.removesuffix(".jsonl") + ".aborted.jsonl")


def record_aborted_spend(output: Path, error: BudgetExceeded, before: Budget) -> None:
    """Keep the cost of the call that crossed a limit, so the budget stays exact."""
    if error.budget is None:
        return
    record = {
        "reason": f"budget: {error.dimension}",
        "cost_usd": str(error.budget.spent.since(before.spent).cost_usd),
        "tokens": error.budget.spent.since(before.spent).tokens,
    }
    path = aborted_spend_path(output)
    start_fresh_line(path)
    with path.open("a", encoding="utf-8") as sink:
        sink.write(json.dumps(record, sort_keys=True) + "\n")


def _done_ids(path: Path) -> set[str]:
    if not path.exists():
        return set()
    done: set[str] = set()
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            done.add(json.loads(line)["question_id"])
        except json.JSONDecodeError, KeyError:
            continue  # a line cut off by a crash; it is redone
    return done


def run_variant(
    variant: Variant,
    questions: Sequence[Question],
    *,
    output: Path,
    budget: Budget,
    seed: int,
) -> RunSummary:
    done = _done_ids(output)
    answered = 0
    skipped = 0
    stopped: str | None = None
    start_fresh_line(output)
    with output.open("a", encoding="utf-8") as sink:
        for question in questions:
            if question.id in done:
                skipped += 1
                continue
            try:
                result = variant.answer(question, budget=budget)
            except BudgetExceeded as error:
                record_aborted_spend(output, error, budget)
                stopped = str(error)
                break
            record = {
                "question_id": question.id,
                "variant": variant.name,
                "seed": seed,
                "answer": result.text,
                "generator": result.generator,
                "cost_usd": str(result.budget.spent.cost_usd - budget.spent.cost_usd),
                "tokens": result.budget.spent.tokens - budget.spent.tokens,
            }
            sink.write(json.dumps(record, sort_keys=True) + "\n")
            sink.flush()
            budget = result.budget
            answered += 1
    return RunSummary(answered=answered, skipped=skipped, stopped_reason=stopped)
