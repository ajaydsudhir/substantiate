"""B0 dev run: closed-book baseline, graded by the pinned judge.

Per question: one strong-tier call for the answer, one call to JUDGE_MODEL for
the verdict. Both are paid. Output goes to data/runs/ (git-ignored).

Resume: answers and verdicts already on disk are not asked again. Their cost and
tokens count toward the budget, so a restart cannot exceed the cap. Calls and
seconds of earlier invocations are not restored; the call and time caps are
per invocation.

    uv run python -m substantiate.evaluation.b0 --size 100 --seed 1
"""

import argparse
import json
import os
import time
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Any

from mlflow import MlflowClient

from substantiate.domain.budget import Budget, BudgetExceeded, Limits, Usage
from substantiate.evaluation import vidore
from substantiate.evaluation.baselines import ClosedBookVariant
from substantiate.evaluation.bootstrap import bootstrap_mean_ci
from substantiate.evaluation.dataset import Question
from substantiate.evaluation.judge import (
    JUDGE_MODEL,
    PROMPT_VERSION,
    AnswerJudge,
    pinned_judge_client,
)
from substantiate.evaluation.mlflow_logging import config_hash, log_run
from substantiate.evaluation.runner import (
    RunSummary,
    Variant,
    VariantAnswer,
    aborted_spend_path,
    record_aborted_spend,
    run_variant,
    sample_questions,
)
from substantiate.jsonl import start_fresh_line
from substantiate.llm.client import StructuredClient
from substantiate.llm.litellm_completer import LiteLLMCompleter
from substantiate.llm.retry import RetryingCompleter
from substantiate.llm.tiers import load_tier_models
from substantiate.llm.types import Tier

GENERATOR_MODEL = "anthropic/claude-haiku-5-5"  # first in the strong tier
ANSWERS_FILE = "b0-dev.answers.jsonl"
VERDICTS_FILE = "b0-dev.verdicts.jsonl"
SUMMARY_FILE = "b0-dev.summary.json"


@dataclass(frozen=True)
class Config:
    dataset_root: Path = Path("data/raw/vidore-finance")
    subset: str = "finance_en"
    size: int = 100
    seed: int = 1
    max_cost_usd: Decimal = Decimal("5")
    max_tokens: int = 2_000_000
    max_calls: int = 1000
    max_seconds: float = 7200.0
    out_dir: Path = Path("data/runs")

    def limits(self) -> Limits:
        return Limits(
            max_tokens=self.max_tokens,
            max_cost_usd=self.max_cost_usd,
            max_calls=self.max_calls,
            max_seconds=self.max_seconds,
        )

    def fingerprint(self, strong_models: Sequence[str]) -> str:
        return config_hash(
            {
                "dataset": f"vidore-v3:{self.subset}",
                "size": self.size,
                "seed": self.seed,
                "generator_tier": list(strong_models),
                "judge_model": JUDGE_MODEL,
                "judge_prompt": PROMPT_VERSION,
            }
        )


class _Tracked:
    """Wraps the variant: keeps the newest budget and each answer's wall time."""

    def __init__(self, inner: Variant) -> None:
        self._inner = inner
        self.name = inner.name
        self.budget: Budget | None = None
        self.seconds: list[float] = []

    def answer(self, question: Question, *, budget: Budget) -> VariantAnswer:
        started = time.monotonic()
        try:
            result = self._inner.answer(question, budget=budget)
        except BudgetExceeded as error:
            # The call that crossed the limit still spent money: keep it.
            self.budget = error.budget or budget
            raise
        self.seconds.append(time.monotonic() - started)
        self.budget = result.budget
        return result


def _read_lines(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    rows: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError:
            continue  # a line cut off by a crash; it is redone
    return rows


def _spent_on_disk(out_dir: Path) -> Usage:
    rows = []
    for name in (ANSWERS_FILE, VERDICTS_FILE):
        rows += _read_lines(out_dir / name)
        rows += _read_lines(aborted_spend_path(out_dir / name))
    return Usage(
        tokens=sum(int(row["tokens"]) for row in rows),
        cost_usd=sum((Decimal(row["cost_usd"]) for row in rows), Decimal(0)),
    )


def read_answers(path: Path) -> dict[str, tuple[str, str | None]]:
    """question id -> (answer text, model that wrote it or None)."""
    return {
        str(row["question_id"]): (str(row["answer"]), row.get("generator"))
        for row in _read_lines(path)
    }


def _grade(
    questions: Sequence[Question],
    answers: dict[str, tuple[str, str | None]],
    judge: AnswerJudge,
    budget: Budget,
    path: Path,
) -> tuple[Budget, str | None]:
    done = {row["question_id"] for row in _read_lines(path)}
    stopped: str | None = None
    start_fresh_line(path)
    with path.open("a", encoding="utf-8") as sink:
        for question in questions:
            if question.id in done or question.id not in answers:
                continue
            if question.gold_answer is None:
                raise ValueError(f"question {question.id} has no gold answer")
            before = budget.spent
            start_budget = budget
            text, generator = answers[question.id]
            try:
                result = judge.grade(
                    question=question.text,
                    gold_answer=question.gold_answer,
                    answer=text,
                    generator_model=generator,
                    budget=budget,
                )
            except BudgetExceeded as error:
                record_aborted_spend(path, error, start_budget)
                budget = error.budget or budget
                stopped = str(error)
                break
            budget = result.budget
            record = {
                "question_id": question.id,
                "label": result.output.label,
                "reason": result.output.reason,
                "cost_usd": str(budget.spent.cost_usd - before.cost_usd),
                "tokens": budget.spent.tokens - before.tokens,
            }
            sink.write(json.dumps(record, sort_keys=True) + "\n")
            sink.flush()
    return budget, stopped


def run_b0(
    questions: Sequence[Question],
    *,
    answerer: StructuredClient,
    strong_models: Sequence[str],
    judge: AnswerJudge,
    config: Config,
    mlflow: MlflowClient,
) -> dict[str, Any]:
    """Answer, grade, summarise and log one B0 run. Returns the summary."""
    out_dir = config.out_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    spent = _spent_on_disk(out_dir)
    start = Budget(limits=config.limits(), spent=spent)

    tracked = _Tracked(ClosedBookVariant(answerer))
    answer_summary: RunSummary = run_variant(
        tracked,
        questions,
        output=out_dir / ANSWERS_FILE,
        budget=start,
        seed=config.seed,
    )
    budget = tracked.budget or start

    answers = read_answers(out_dir / ANSWERS_FILE)
    budget, grade_stop = _grade(
        questions, answers, judge, budget, out_dir / VERDICTS_FILE
    )

    verdicts = _read_lines(out_dir / VERDICTS_FILE)
    correct = [1.0 if row["label"] == "correct" else 0.0 for row in verdicts]
    if not correct:
        raise RuntimeError("no verdicts: nothing to summarise")
    interval = bootstrap_mean_ci(correct, seed=config.seed)
    seconds = tracked.seconds
    summary: dict[str, Any] = {
        "dataset": f"vidore-v3:{config.subset}",
        "sampled": len(questions),
        "graded": len(verdicts),
        "accuracy": interval.mean,
        "ci_low": interval.low,
        "ci_high": interval.high,
        "cost_usd": str(budget.spent.cost_usd),
        "tokens": budget.spent.tokens,
        "latency_mean_s": sum(seconds) / len(seconds) if seconds else None,
        "answers_this_invocation": len(seconds),
        "stopped": answer_summary.stopped_reason or grade_stop,
    }
    (out_dir / SUMMARY_FILE).write_text(
        json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    log_run(
        mlflow,
        experiment_name="B0",
        run_name=f"B0-dev-n{config.size}-seed{config.seed}",
        params={
            "config_hash": config.fingerprint(strong_models),
            "generator_model": GENERATOR_MODEL,
            "judge_model": JUDGE_MODEL,
            "judge_prompt": PROMPT_VERSION,
            "dataset": summary["dataset"],
            "size": config.size,
            "seed": config.seed,
        },
        metrics={
            "accuracy": summary["accuracy"],
            "ci_low": summary["ci_low"],
            "ci_high": summary["ci_high"],
            "cost_usd": float(budget.spent.cost_usd),
            "tokens": float(budget.spent.tokens),
            "latency_mean_s": summary["latency_mean_s"] or 0.0,
        },
    )
    return summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="B0 closed-book dev run.")
    parser.add_argument("--size", type=int, default=100)
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument(
        "--dataset-root", type=Path, default=Path("data/raw/vidore-finance")
    )
    parser.add_argument("--out-dir", type=Path, default=Path("data/runs"))
    parser.add_argument("--cap-usd", type=Decimal, required=True)
    args = parser.parse_args(argv)

    config = Config(
        dataset_root=args.dataset_root,
        size=args.size,
        seed=args.seed,
        out_dir=args.out_dir,
        max_cost_usd=args.cap_usd,
    )
    questions = sample_questions(
        list(vidore.load(config.dataset_root, subset=config.subset)),
        config.size,
        config.seed,
    )
    completer = RetryingCompleter(LiteLLMCompleter())
    answerer = StructuredClient(
        completer=completer, models=load_tier_models(), max_output_tokens=2048
    )
    judge = AnswerJudge(client=pinned_judge_client(completer))
    mlflow = MlflowClient(
        tracking_uri=os.environ.get("MLFLOW_TRACKING_URI", "http://127.0.0.1:5000")
    )
    summary = run_b0(
        questions,
        answerer=answerer,
        strong_models=load_tier_models()[Tier.STRONG],
        judge=judge,
        config=config,
        mlflow=mlflow,
    )
    print(json.dumps(summary, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
