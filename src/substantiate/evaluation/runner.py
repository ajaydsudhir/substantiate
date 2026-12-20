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


@dataclass(frozen=True)
class VariantAnswer:
    text: str
    budget: Budget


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
    with output.open("a", encoding="utf-8") as sink:
        for question in questions:
            if question.id in done:
                skipped += 1
                continue
            try:
                result = variant.answer(question, budget=budget)
            except BudgetExceeded as error:
                stopped = str(error)
                break
            record = {
                "question_id": question.id,
                "variant": variant.name,
                "seed": seed,
                "answer": result.text,
                "cost_usd": str(result.budget.spent.cost_usd - budget.spent.cost_usd),
                "tokens": result.budget.spent.tokens - budget.spent.tokens,
            }
            sink.write(json.dumps(record, sort_keys=True) + "\n")
            sink.flush()
            budget = result.budget
            answered += 1
    return RunSummary(answered=answered, skipped=skipped, stopped_reason=stopped)
