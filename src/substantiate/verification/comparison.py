"""Compare candidate verifier models on the same labelled pairs (plan commit 140).

Each candidate gets its own single-model client, so the tier mapping cannot fall
back to another model and mix results. Every candidate is scored on the same
pairs with the same prompt. Results are reported per dataset, never pooled.

Strictness: the same verdicts are read two ways. Strict counts only `supports`
as supported. Lenient also counts `partially_supports`. The gap between the two
rates is the sensitivity to strictness. A 2026 citation-faithfulness audit
reports unsupported-citation rates from 3% to 18% from strictness alone, so each
figure must name the verifier, prompt version and reading (architecture 14).

Batch: the planned paid run uses the batch helper (commit 67) to halve cost. This
module scores synchronously, so it also works offline with fakes and in tests.
"""

from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass
from decimal import Decimal

from substantiate.domain.budget import Budget
from substantiate.domain.enums import RelationshipType
from substantiate.evaluation.claim_pairs import LabelledPair
from substantiate.llm.client import StructuredClient
from substantiate.llm.types import LLMClient, Tier
from substantiate.verification.calibration import DatasetReport, Outcome, report, score
from substantiate.verification.relationship import (
    PROMPT_VERSION,
    VERIFIER_MAX_OUTPUT_TOKENS,
)


@dataclass(frozen=True)
class CandidateResult:
    model: str
    prompt_version: str
    reports: Mapping[str, DatasetReport]
    strict_supported: Mapping[str, float]
    lenient_supported: Mapping[str, float]
    spent_usd: Decimal
    calls: int
    seconds_per_call: float


def supported_rates(outcomes: Sequence[Outcome]) -> tuple[float, float]:
    """(strict, lenient) share of verdicts that count as supported. Empty gives 0.0."""
    if not outcomes:
        return 0.0, 0.0
    n = len(outcomes)
    strict = sum(o.predicted is RelationshipType.SUPPORTS for o in outcomes)
    lenient = sum(
        o.predicted in (RelationshipType.SUPPORTS, RelationshipType.PARTIALLY_SUPPORTS)
        for o in outcomes
    )
    return strict / n, lenient / n


def evaluate_candidate(
    model: str,
    client: LLMClient,
    pairs_by_dataset: Mapping[str, Sequence[LabelledPair]],
    *,
    budget: Budget,
) -> CandidateResult:
    """Score one candidate on every dataset. The budget caps the whole candidate."""
    reports: dict[str, DatasetReport] = {}
    strict: dict[str, float] = {}
    lenient: dict[str, float] = {}
    for dataset, pairs in pairs_by_dataset.items():
        outcomes, skipped, budget, stopped = score(pairs, client=client, budget=budget)
        if stopped:
            # A partial candidate would compare unequal samples, so refuse it.
            raise RuntimeError(f"{model}: budget ran out on {dataset}; raise --cap-usd")
        reports[dataset] = report(dataset, outcomes, skipped)
        strict[dataset], lenient[dataset] = supported_rates(outcomes)
    calls = budget.spent.calls
    return CandidateResult(
        model=model,
        prompt_version=PROMPT_VERSION,
        reports=reports,
        strict_supported=strict,
        lenient_supported=lenient,
        spent_usd=budget.spent.cost_usd,
        calls=calls,
        seconds_per_call=(budget.spent.seconds / calls) if calls else 0.0,
    )


def render_markdown(results: Sequence[CandidateResult]) -> str:
    """One table per dataset. Each row names the model, prompt and both readings."""
    lines: list[str] = []
    datasets = sorted({d for r in results for d in r.reports})
    for dataset in datasets:
        lines += [
            f"### {dataset}",
            "",
            "| Model | Prompt | Scored | Failed | Macro-F1 (95% CI) | Accuracy (95% CI)"
            " | Supported, strict | Supported, lenient | s/call | Cost USD |",
            "|---|---|---|---|---|---|---|---|---|---|",
        ]
        for r in results:
            rep = r.reports.get(dataset)
            if rep is None:
                continue
            if rep.accuracy is None:
                accuracy, macro = "n/a", "n/a"
            else:
                accuracy = (
                    f"{rep.accuracy.mean:.3f} ({rep.accuracy.low:.3f} to"
                    f" {rep.accuracy.high:.3f})"
                )
                macro = f"{rep.macro_f1:.3f}"
                if rep.macro_f1_ci is not None:
                    macro += (
                        f" ({rep.macro_f1_ci.low:.3f} to {rep.macro_f1_ci.high:.3f})"
                    )
            lines.append(
                f"| {r.model} | {r.prompt_version} | {rep.scored} | {rep.failed}"
                f" | {macro} | {accuracy} | {r.strict_supported[dataset]:.3f}"
                f" | {r.lenient_supported[dataset]:.3f} | {r.seconds_per_call:.2f}"
                f" | {r.spent_usd} |"
            )
        lines.append("")
    return "\n".join(lines)


def sample_per_dataset(
    pairs_by_dataset: Mapping[str, Sequence[LabelledPair]],
    *,
    per_dataset: int,
    seed: int,
) -> dict[str, list[LabelledPair]]:
    """Seeded sample of each dataset, in source order. Same seed, same sample."""
    import random

    sampled: dict[str, list[LabelledPair]] = {}
    for dataset, pairs in pairs_by_dataset.items():
        if len(pairs) <= per_dataset:
            sampled[dataset] = list(pairs)
            continue
        chosen = set(random.Random(seed).sample(range(len(pairs)), per_dataset))
        sampled[dataset] = [p for i, p in enumerate(pairs) if i in chosen]
    return sampled


def main(argv: list[str] | None = None) -> int:
    """Compare verifier candidates on a seeded sample. Paid: one cap per candidate.

        uv run python -m substantiate.verification.comparison --cap-usd 2 \
            --candidate anthropic/claude-haiku-5-5 --candidate openai/gpt-6-luna
    """
    import argparse
    import json
    from pathlib import Path

    from substantiate.domain.budget import Limits
    from substantiate.evaluation import sciclaimeval, scifact, sciver
    from substantiate.llm.litellm_completer import LiteLLMCompleter
    from substantiate.llm.retry import RetryingCompleter

    parser = argparse.ArgumentParser(description="Compare verifier candidates.")
    parser.add_argument("--candidate", action="append", required=True)
    parser.add_argument("--cap-usd", type=Decimal, required=True)
    parser.add_argument("--per-dataset", type=int, default=70)
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--sciver-root", type=Path, default=Path("data/raw/sciver"))
    parser.add_argument(
        "--sciclaimeval-root", type=Path, default=Path("data/raw/sciclaimeval/data")
    )
    parser.add_argument("--scifact-root", type=Path, default=Path("data/raw/scifact"))
    parser.add_argument("--out-dir", type=Path, default=Path("data/runs"))
    args = parser.parse_args(argv)

    all_pairs = {
        "sciver-valset": [
            p
            for p in sciver.pairs(args.sciver_root, split="valset")
            if p.evidence_text is not None
        ],
        "sciclaimeval-task1": [
            p for p in sciclaimeval.pairs(args.sciclaimeval_root) if p.evidence_text
        ],
        "scifact-dev": list(scifact.pairs(args.scifact_root, split="dev")),
    }
    sample = sample_per_dataset(all_pairs, per_dataset=args.per_dataset, seed=args.seed)

    results: list[CandidateResult] = []
    for model in args.candidate:
        client = StructuredClient(
            completer=RetryingCompleter(LiteLLMCompleter()),
            models={Tier.CHEAP: (model,)},
            max_output_tokens=VERIFIER_MAX_OUTPUT_TOKENS,
        )
        budget = Budget(
            limits=Limits(
                max_tokens=50_000_000,  # the USD cap binds; see calibration.main
                max_cost_usd=args.cap_usd,
                max_calls=20_000,
                max_seconds=6 * 3600.0,
            )
        )
        results.append(evaluate_candidate(model, client, sample, budget=budget))

    args.out_dir.mkdir(parents=True, exist_ok=True)
    summary = [
        {
            "model": r.model,
            "prompt_version": r.prompt_version,
            "spent_usd": str(r.spent_usd),
            "calls": r.calls,
            "seconds_per_call": r.seconds_per_call,
            "strict_supported": r.strict_supported,
            "lenient_supported": r.lenient_supported,
            "reports": {
                name: {
                    "scored": rep.scored,
                    "failed": rep.failed,
                    "skipped_image_only": rep.skipped_image_only,
                    "macro_f1": rep.macro_f1,
                    "macro_f1_ci": asdict(rep.macro_f1_ci) if rep.macro_f1_ci else None,
                    "accuracy": asdict(rep.accuracy) if rep.accuracy else None,
                    "confusion": rep.confusion,
                }
                for name, rep in r.reports.items()
            },
        }
        for r in results
    ]
    (args.out_dir / "verifier-comparison.json").write_text(
        json.dumps(summary, indent=2, sort_keys=True), encoding="utf-8"
    )
    print(render_markdown(results))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
