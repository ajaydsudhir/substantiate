"""Paired significance for the main comparisons, from the judge's verdict files.

Each verdict file holds one JSON object per question: question_id and label
("correct" or anything else). Two variants are compared on the questions they
share. The paired bootstrap resamples the same questions for both sides, so
the interval is for the difference in accuracy, A minus B.

An interval that excludes 0 is reported as a difference. An interval that
contains 0 is reported as no detectable difference at this size. Small subsets
give wide intervals; the table shows n so that is visible.

    uv run python -m substantiate.evaluation.significance \
        --out docs/results/significance.md

Seeded: the same files give the same table.
"""

import argparse
import json
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from substantiate.evaluation.bootstrap import (
    Interval,
    bootstrap_mean_ci,
    paired_bootstrap_difference,
)

RUNS = Path("data/runs")
SEED = 1
# (label, verdict file). The 100-question ViDoRe finance dev set and the 10-question
# agent dev set are separate runs; they are never compared with each other.
# Primary B2 and B3 use the shipped verifier (gpt-6-luna), in final-tier/. The
# Haiku-verifier run is a sensitivity check (docs/results/verification.md).
DEV_100 = {
    "B0": RUNS / "b0-dev.verdicts.jsonl",
    "B2": RUNS / "final-tier" / "verified-rag-dev.b2.verdicts.jsonl",
    "B3": RUNS / "final-tier" / "verified-rag-dev.b3.verdicts.jsonl",
}
SENSITIVITY_100 = {
    "B2": RUNS / "final-tier" / "verified-rag-dev.b2.verdicts.jsonl",
    "B3 (Haiku verifier)": RUNS / "verified-rag-dev.b3.verdicts.jsonl",
}
DEV_10 = {
    "B3": RUNS / "agents-dev" / "b3.verdicts.jsonl",
    "B4": RUNS / "agents-dev" / "b4.verdicts.jsonl",
    "B5": RUNS / "agents-dev" / "b5.verdicts.jsonl",
    "B6": RUNS / "agents-dev" / "b6.verdicts.jsonl",
}
COMPARISONS_100 = (("B2", "B0"), ("B3", "B2"))
COMPARISONS_SENSITIVITY = (("B3 (Haiku verifier)", "B2"),)
COMPARISONS_10 = (("B4", "B3"), ("B5", "B4"), ("B6", "B5"))


@dataclass(frozen=True)
class Scores:
    name: str
    by_question: dict[str, float]  # question id -> 1.0 correct, 0.0 otherwise


def read_scores(name: str, path: Path) -> Scores:
    by_question: dict[str, float] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        qid = str(row["question_id"])
        if qid in by_question:
            raise ValueError(f"{path}: question {qid} appears twice")
        by_question[qid] = 1.0 if row["label"] == "correct" else 0.0
    return Scores(name, by_question)


@dataclass(frozen=True)
class Comparison:
    a: str
    b: str
    n: int
    accuracy_a: float
    accuracy_b: float
    difference: Interval

    @property
    def detectable(self) -> bool:
        return self.difference.low > 0 or self.difference.high < 0


def compare(a: Scores, b: Scores) -> Comparison:
    shared = sorted(set(a.by_question) & set(b.by_question))
    if not shared:
        raise ValueError(f"{a.name} and {b.name} share no questions")
    if set(a.by_question) != set(b.by_question):
        raise ValueError(
            f"{a.name} and {b.name} answer different questions; "
            "compare only paired runs"
        )
    xs = [a.by_question[q] for q in shared]
    ys = [b.by_question[q] for q in shared]
    return Comparison(
        a=a.name,
        b=b.name,
        n=len(shared),
        accuracy_a=sum(xs) / len(xs),
        accuracy_b=sum(ys) / len(ys),
        difference=paired_bootstrap_difference(xs, ys, seed=SEED),
    )


def accuracy_interval(scores: Scores) -> Interval:
    return bootstrap_mean_ci(list(scores.by_question.values()), seed=SEED)


def _pct(value: float) -> str:
    return f"{value:.3f}"


def table(
    title: str,
    scores: dict[str, Scores],
    pairs: Sequence[tuple[str, str]],
) -> list[str]:
    lines = [
        f"### {title}",
        "",
        "| Variant | n | Accuracy (95% CI) |",
        "|---|---|---|",
    ]
    for name, data in scores.items():
        ci = accuracy_interval(data)
        lines.append(
            f"| {name} | {len(data.by_question)} | "
            f"{_pct(ci.mean)} ({_pct(ci.low)} to {_pct(ci.high)}) |"
        )
    lines += [
        "",
        "| Comparison A minus B | n | Difference (95% CI) | Detectable at 95% |",
        "|---|---|---|---|",
    ]
    for a, b in pairs:
        result = compare(scores[a], scores[b])
        lines.append(
            f"| {a} minus {b} | {result.n} | "
            f"{_pct(result.difference.mean)} ({_pct(result.difference.low)} to "
            f"{_pct(result.difference.high)}) | "
            f"{'yes' if result.detectable else 'no'} |"
        )
    lines.append("")
    return lines


def build_report(
    dev_100: dict[str, Path] = DEV_100,
    dev_10: dict[str, Path] = DEV_10,
    sensitivity: dict[str, Path] = SENSITIVITY_100,
) -> str:
    scores_100 = {n: read_scores(n, p) for n, p in dev_100.items()}
    scores_10 = {n: read_scores(n, p) for n, p in dev_10.items()}
    scores_sens = {n: read_scores(n, p) for n, p in sensitivity.items()}
    lines = [
        "# Paired significance: dev results",
        "",
        "Generated by `substantiate.evaluation.significance` from the judge verdict "
        "files in `data/runs`. Paired percentile bootstrap, 2000 resamples, seed "
        f"{SEED}. Dev subsets only. Full-run results are not in this file; they "
        "come from the full run (plan commit 207).",
        "",
    ]
    lines += table(
        "ViDoRe V3 finance, 100-question dev subset",
        scores_100,
        COMPARISONS_100,
    )
    lines += table(
        "Verifier sensitivity: B3 with Haiku as the verifier, same 100 questions",
        scores_sens,
        COMPARISONS_SENSITIVITY,
    )
    lines += table(
        "Agent variants, 10-question dev subset",
        scores_10,
        COMPARISONS_10,
    )
    lines += [
        'A "no" in the last column means the interval contains 0 at this size. It',
        "does not mean the variants are equal.",
        "",
    ]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Paired significance table.")
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args(argv)
    report = build_report()
    if args.out:
        args.out.write_text(report, encoding="utf-8")
        print(f"wrote {args.out}")
    else:
        print(report)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
