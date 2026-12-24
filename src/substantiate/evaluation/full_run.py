"""Resumable full run: one output file per (dataset, variant), under one cost cap.

Each pair writes `<out>/<dataset>.<variant>.jsonl` through the experiment runner,
so a killed run resumes at the first unanswered question. The dollar cap is
global. Before a pair starts, the cost already written to every output file in
the folder is added up, so a restart cannot spend past the cap again. A pair
that finds no money left is skipped and the summary says so.

`summary.json` has no timestamps, so the same inputs give the same bytes. It is
written when the run ends normally. If the run is killed, the output files are
the record and the rerun writes the summary.

Variants: only B0 (closed-book) is wired here, because it needs the LLM client
and no corpus. The retrieval and agent variants need ingested corpora and the
database, so they are run by their own experiment scripts for now.

    uv run python -m substantiate.evaluation.full_run --dry-run
    uv run python -m substantiate.evaluation.full_run --cap-usd 5.00 --size 100

A live run spends money (plan section 10). Dry run makes no model or network call.
"""

import argparse
import json
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

from substantiate.domain.budget import Budget, Limits
from substantiate.evaluation.baselines import ClosedBookVariant
from substantiate.evaluation.dataset import Question
from substantiate.evaluation.freshqa import FreshQAAdapter
from substantiate.evaluation.gapset_adapter import GapSetAdapter
from substantiate.evaluation.hotpotqa import HotpotQAAdapter
from substantiate.evaluation.qasper import QasperAdapter
from substantiate.evaluation.runner import Variant, run_variant, sample_questions
from substantiate.evaluation.scifact import questions as scifact_questions
from substantiate.evaluation.wikicontradict import WikiContradictAdapter
from substantiate.llm.client import StructuredClient
from substantiate.llm.litellm_completer import LiteLLMCompleter
from substantiate.llm.retry import RetryingCompleter
from substantiate.llm.tiers import load_tier_models

DATA_ROOT = Path("data/raw")
GAPSET_ITEMS = Path("data/gapset/items.jsonl")
DEFAULT_OUT = Path("data/runs/full")
SUMMARY = "summary.json"
TOKEN_LIMIT = 50_000_000
CALL_LIMIT = 100_000
SECONDS_LIMIT = 24 * 3600.0


@dataclass(frozen=True)
class DatasetSource:
    name: str
    load: Callable[[], Iterable[Question]]


def sources(root: Path = DATA_ROOT) -> dict[str, DatasetSource]:
    """The datasets a full run can use. Each loads only local files."""
    return {
        "wikicontradict": DatasetSource(
            "wikicontradict",
            lambda: WikiContradictAdapter(root / "wikicontradict").load("full"),
        ),
        "freshqa": DatasetSource(
            "freshqa", lambda: FreshQAAdapter(root / "freshqa").load("test")
        ),
        "hotpotqa": DatasetSource(
            "hotpotqa", lambda: HotpotQAAdapter(root / "hotpotqa").load("validation")
        ),
        "qasper": DatasetSource(
            "qasper", lambda: QasperAdapter(root / "qasper").load("dev")
        ),
        "scifact": DatasetSource(
            "scifact", lambda: scifact_questions(root / "scifact", split="dev")
        ),
        "gapset": DatasetSource(
            "gapset", lambda: GapSetAdapter(GAPSET_ITEMS).load("verified")
        ),
    }


@dataclass(frozen=True)
class PairResult:
    dataset: str
    variant: str
    answered: int
    skipped: int
    spent_usd: Decimal
    stopped: str | None


def _sum_costs(paths: Iterable[Path]) -> Decimal:
    total = Decimal(0)
    for path in paths:
        if not path.exists():
            continue
        for line in path.read_text(encoding="utf-8").splitlines():
            try:
                total += Decimal(json.loads(line)["cost_usd"])
            except json.JSONDecodeError, KeyError:
                continue  # a line cut off by a crash; the runner redoes it
    return total


def spent_so_far(out_dir: Path) -> Decimal:
    """Cost already written to every output file in `out_dir`."""
    return _sum_costs(out_dir.glob("*.jsonl"))


def _budget(cost_cap: Decimal) -> Budget:
    return Budget(
        limits=Limits(
            max_tokens=TOKEN_LIMIT,
            max_cost_usd=cost_cap,
            max_calls=CALL_LIMIT,
            max_seconds=SECONDS_LIMIT,
        )
    )


def run_full(
    *,
    questions: Mapping[str, Sequence[Question]],
    variants: Mapping[str, Variant],
    out_dir: Path,
    cap_usd: Decimal,
    seed: int,
) -> list[PairResult]:
    """Run every dataset with every variant, in sorted order.

    A variant that raises stops the run; the output written so far is kept and a
    rerun resumes. A pair that starts with nothing left under the cap is skipped.
    """
    if cap_usd <= 0:
        raise ValueError("cap_usd must be positive")
    out_dir.mkdir(parents=True, exist_ok=True)
    results: list[PairResult] = []
    for dataset in sorted(questions):
        for variant_name in sorted(variants):
            output = out_dir / f"{dataset}.{variant_name}.jsonl"
            remaining = cap_usd - spent_so_far(out_dir)
            if remaining <= 0:
                results.append(
                    PairResult(dataset, variant_name, 0, 0, Decimal(0), "cap reached")
                )
                continue
            summary = run_variant(
                variants[variant_name],
                questions[dataset],
                output=output,
                budget=_budget(remaining),
                seed=seed,
            )
            results.append(
                PairResult(
                    dataset,
                    variant_name,
                    summary.answered,
                    summary.skipped,
                    _sum_costs([output]),
                    summary.stopped_reason,
                )
            )
    _write_summary(out_dir, results, cap_usd)
    return results


def _write_summary(out_dir: Path, results: list[PairResult], cap_usd: Decimal) -> None:
    body = {
        "cap_usd": str(cap_usd),
        "spent_usd": str(spent_so_far(out_dir)),
        "pairs": [
            {
                "dataset": r.dataset,
                "variant": r.variant,
                "answered": r.answered,
                "skipped": r.skipped,
                "spent_usd": str(r.spent_usd),
                "stopped": r.stopped,
            }
            for r in results
        ],
    }
    (out_dir / SUMMARY).write_text(
        json.dumps(body, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )


def _live_variants(names: Sequence[str]) -> dict[str, Variant]:
    wired: dict[str, Variant] = {}
    if "B0" in names:
        client = StructuredClient(
            completer=RetryingCompleter(LiteLLMCompleter()),
            models=load_tier_models(),
            max_output_tokens=2048,
        )
        wired["B0"] = ClosedBookVariant(client)
    missing = [n for n in names if n not in wired]
    if missing:
        raise SystemExit(
            f"variants {missing} need corpora and the database; this command wires B0"
        )
    return wired


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Resumable full run.")
    parser.add_argument("--datasets", nargs="+", default=sorted(sources()))
    parser.add_argument("--variants", nargs="+", default=["B0"])
    parser.add_argument("--size", type=int, default=300)
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--cap-usd", type=Decimal, default=None)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)

    available = sources()
    unknown = [d for d in args.datasets if d not in available]
    if unknown:
        parser.error(f"unknown datasets: {unknown}; use {sorted(available)}")
    loaded: dict[str, list[Question]] = {}
    for name in args.datasets:
        try:
            items = list(available[name].load())
        except (FileNotFoundError, OSError) as error:
            print(f"{name}: not available ({error})")
            continue
        loaded[name] = sample_questions(items, args.size, args.seed)
        print(f"{name}: {len(loaded[name])} questions")

    if args.dry_run:
        pairs = len(loaded) * len(args.variants)
        print(f"plan: {len(loaded)} datasets x {len(args.variants)} variants = {pairs}")
        print("no model call made")
        return 0
    if args.cap_usd is None:
        parser.error("--cap-usd is required unless --dry-run")
    results = run_full(
        questions=loaded,
        variants=_live_variants(args.variants),
        out_dir=args.out,
        cap_usd=args.cap_usd,
        seed=args.seed,
    )
    for result in results:
        print(
            f"{result.dataset} {result.variant}: answered {result.answered}, "
            f"skipped {result.skipped}, spent ${result.spent_usd}, "
            f"stopped {result.stopped or 'no'}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
