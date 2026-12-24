"""Verifier calibration: score the relationship verifier on labelled pairs, per dataset.

Scoring rules, fixed in advance:
- Pairs with image-only evidence are skipped and counted. The text verifier
  cannot see them, so scoring them would measure the skip, not the verifier.
- A pair the verifier fails on (VerificationFailed) counts as wrong for accuracy
  and as an unmatched prediction for F1. Failures are reported, not dropped.
- Macro-F1 averages over the gold labels that a dataset has (supports and
  contradicts). Predicted types outside those two are errors, not a label of
  their own, so the four types with no source label do not pull the mean down.
- Each dataset is reported separately. Results are never pooled, because the
  label definitions differ (ADR 0007).
"""

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import asdict, dataclass
from uuid import NAMESPACE_URL, UUID, uuid5

from substantiate.domain.budget import Budget, BudgetExceeded
from substantiate.domain.claims import Claim
from substantiate.domain.enums import Modality, RelationshipType
from substantiate.domain.evidence import Evidence, content_hash
from substantiate.evaluation.bootstrap import (
    Interval,
    bootstrap_mean_ci,
    bootstrap_statistic_ci,
)
from substantiate.evaluation.claim_pairs import LabelledPair
from substantiate.evaluation.entailment import confusion_matrix
from substantiate.llm.types import LLMClient, Tier
from substantiate.verification.relationship import (
    VERIFIER_MAX_OUTPUT_TOKENS,
    VerificationFailed,
    verify_pair,
)

FAILED = "failed"
ALL_TYPES = tuple(t.value for t in RelationshipType)


@dataclass(frozen=True)
class Outcome:
    pair_id: str
    gold: RelationshipType
    predicted: RelationshipType | None  # None: the verifier failed
    lossy: bool


@dataclass(frozen=True)
class DatasetReport:
    dataset: str
    scored: int
    skipped_image_only: int
    failed: int
    accuracy: Interval | None
    macro_f1: float | None
    confusion: dict[str, dict[str, int]]
    lossy_pairs: int
    complete: bool  # False when the budget stopped the run part way through
    macro_f1_ci: Interval | None  # 95% bootstrap interval for macro_f1


def _uuid(dataset: str, *parts: str) -> UUID:
    return uuid5(NAMESPACE_URL, "/".join((dataset, *parts)))


def to_domain(pair: LabelledPair) -> tuple[Claim, Evidence]:
    """Wrap a labelled pair in the domain types the verifier takes. Ids are derived."""
    if pair.evidence_text is None:
        raise ValueError("only pairs with text evidence can be scored")
    investigation = _uuid(pair.dataset, "investigation")
    claim = Claim(
        id=_uuid(pair.dataset, pair.pair_id, "claim"),
        investigation_id=investigation,
        text=pair.claim,
        claim_type="calibration",
    )
    modality = Modality.TABLE if pair.evidence_kind == "table" else Modality.TEXT
    evidence = Evidence(
        id=_uuid(pair.dataset, pair.pair_id, "evidence"),
        source_id=_uuid(pair.dataset, pair.pair_id, "source"),
        content=pair.evidence_text,
        modality=modality,
        extraction_method="calibration-source-text",
        content_hash=content_hash(pair.evidence_text),
    )
    return claim, evidence


def score(
    pairs: Iterable[LabelledPair],
    *,
    client: LLMClient,
    budget: Budget,
    tier: Tier = Tier.CHEAP,
) -> tuple[list[Outcome], int, Budget, bool]:
    """Run the verifier on each text pair.

    Returns outcomes, skipped count, budget, and whether the budget stopped the run.
    Outcomes finished before a stop are kept, so the partial result is reported.
    """
    outcomes: list[Outcome] = []
    skipped = 0
    for pair in pairs:
        if pair.evidence_text is None:
            skipped += 1
            continue
        claim, evidence = to_domain(pair)
        try:
            relationship, budget = verify_pair(
                claim, evidence, client=client, budget=budget, tier=tier
            )
        except VerificationFailed as failed:
            budget = failed.budget
            outcomes.append(Outcome(pair.pair_id, pair.gold, None, pair.lossy))
            continue
        except BudgetExceeded as error:
            return outcomes, skipped, error.budget or budget, True
        outcomes.append(
            Outcome(pair.pair_id, pair.gold, relationship.relationship_type, pair.lossy)
        )
    return outcomes, skipped, budget, False


def _macro_f1(outcomes: Sequence[Outcome], labels: Sequence[str]) -> float:
    """Mean F1 over the gold labels, for any subset of outcomes (for bootstrap)."""
    gold = [o.gold.value for o in outcomes]
    predicted = [o.predicted.value if o.predicted else FAILED for o in outcomes]
    return sum(_f1(label, gold, predicted) for label in labels) / len(labels)


def _macro_f1_if_all_labels(
    outcomes: Sequence[Outcome], labels: Sequence[str]
) -> float | None:
    """Macro-F1 for a resample, or None when a gold label is missing from it.

    A missing label has an undefined F1, so scoring it as 0 would bias the interval.
    """
    if {o.gold.value for o in outcomes} != set(labels):
        return None
    return _macro_f1(outcomes, labels)


def _f1(label: str, gold: Sequence[str], predicted: Sequence[str]) -> float:
    tp = sum(g == label and p == label for g, p in zip(gold, predicted, strict=True))
    fp = sum(g != label and p == label for g, p in zip(gold, predicted, strict=True))
    fn = sum(g == label and p != label for g, p in zip(gold, predicted, strict=True))
    denominator = 2 * tp + fp + fn
    return 0.0 if denominator == 0 else 2 * tp / denominator


def report(
    dataset: str,
    outcomes: Sequence[Outcome],
    skipped_image_only: int,
    *,
    complete: bool = True,
) -> DatasetReport:
    if not outcomes:
        return DatasetReport(
            dataset=dataset,
            scored=0,
            skipped_image_only=skipped_image_only,
            failed=0,
            accuracy=None,
            macro_f1=None,
            confusion={},
            lossy_pairs=0,
            complete=complete,
            macro_f1_ci=None,
        )
    gold = [o.gold.value for o in outcomes]
    predicted = [o.predicted.value if o.predicted else FAILED for o in outcomes]
    correct = [1.0 if g == p else 0.0 for g, p in zip(gold, predicted, strict=True)]
    gold_labels = sorted(set(gold))
    macro = _macro_f1(outcomes, gold_labels)
    macro_interval = bootstrap_statistic_ci(
        outcomes, lambda rows: _macro_f1_if_all_labels(rows, gold_labels)
    )
    return DatasetReport(
        dataset=dataset,
        scored=len(outcomes),
        skipped_image_only=skipped_image_only,
        failed=sum(o.predicted is None for o in outcomes),
        accuracy=bootstrap_mean_ci(correct),
        macro_f1=macro,
        confusion=confusion_matrix(gold, predicted, labels=[*ALL_TYPES, FAILED]),
        lossy_pairs=sum(o.lossy for o in outcomes),
        complete=complete,
        macro_f1_ci=macro_interval,
    )


def calibrate(
    pairs_by_dataset: Mapping[str, Iterable[LabelledPair]],
    *,
    client: LLMClient,
    budget: Budget,
) -> tuple[dict[str, DatasetReport], Budget]:
    """Score each dataset on its own. The budget is shared across datasets.

    When the budget runs out, the dataset in progress is reported as incomplete
    and the datasets after it are not run.
    """
    reports: dict[str, DatasetReport] = {}
    for dataset, pairs in pairs_by_dataset.items():
        outcomes, skipped, budget, stopped = score(pairs, client=client, budget=budget)
        reports[dataset] = report(dataset, outcomes, skipped, complete=not stopped)
        if stopped:
            break
    return reports, budget


def main(argv: list[str] | None = None) -> int:
    """Run the calibration on the labelled sets in data/raw. Paid: uses the cheap tier.

    uv run python -m substantiate.verification.calibration --cap-usd 5
    """
    import argparse
    import json
    from decimal import Decimal
    from itertools import islice
    from pathlib import Path

    from substantiate.domain.budget import Limits
    from substantiate.evaluation import musciclaims, sciclaimeval, scifact, sciver
    from substantiate.llm.client import StructuredClient
    from substantiate.llm.litellm_completer import LiteLLMCompleter
    from substantiate.llm.retry import RetryingCompleter
    from substantiate.llm.tiers import load_tier_models
    from substantiate.llm.types import Tier

    parser = argparse.ArgumentParser(description="Calibrate the relationship verifier.")
    parser.add_argument("--cap-usd", type=Decimal, required=True)
    parser.add_argument(
        "--cheap-model",
        default=None,
        help="LiteLLM id to use as the cheap tier instead of tiers.yaml",
    )
    parser.add_argument(
        "--limit", type=int, default=None, help="pairs per dataset (smoke test)"
    )
    parser.add_argument("--sciver-root", type=Path, default=Path("data/raw/sciver"))
    parser.add_argument(
        "--sciclaimeval-root", type=Path, default=Path("data/raw/sciclaimeval/data")
    )
    parser.add_argument("--scifact-root", type=Path, default=Path("data/raw/scifact"))
    parser.add_argument(
        "--musciclaims-root", type=Path, default=Path("data/raw/musciclaims")
    )
    parser.add_argument(
        "--out", type=Path, default=Path("data/runs/verifier-calibration.json")
    )
    args = parser.parse_args(argv)

    models = load_tier_models()
    if args.cheap_model:
        models = {**models, Tier.CHEAP: (args.cheap_model,)}
    client = StructuredClient(
        completer=RetryingCompleter(LiteLLMCompleter()),
        models=models,
        max_output_tokens=VERIFIER_MAX_OUTPUT_TOKENS,
    )
    budget = Budget(
        limits=Limits(
            # The USD cap is the binding limit. A token cap of 5M stopped the first
            # full run after about 600 calls; each pair costs roughly 5k tokens.
            max_tokens=50_000_000,
            max_cost_usd=args.cap_usd,
            max_calls=20_000,
            max_seconds=6 * 3600.0,
        )
    )

    def take(pairs: Iterable[LabelledPair]) -> Iterable[LabelledPair]:
        return islice(pairs, args.limit) if args.limit is not None else pairs

    pairs_by_dataset = {
        "sciver-valset": take(sciver.pairs(args.sciver_root, split="valset")),
        "sciclaimeval-task1": take(sciclaimeval.pairs(args.sciclaimeval_root)),
        "scifact-dev": take(scifact.pairs(args.scifact_root, split="dev")),
        # Figure-only evidence: every pair is skipped as image-only (see ADR 0007).
        "musciclaims-test": take(musciclaims.pairs(args.musciclaims_root)),
    }
    reports, budget = calibrate(pairs_by_dataset, client=client, budget=budget)

    summary = {
        "spent_usd": str(budget.spent.cost_usd),
        "calls": budget.spent.calls,
        "datasets": {
            name: {
                **{k: v for k, v in asdict(r).items() if k != "accuracy"},
                "accuracy": asdict(r.accuracy) if r.accuracy else None,
            }
            for name, r in reports.items()
        },
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(summary, indent=2, sort_keys=True), encoding="utf-8")
    print(json.dumps(summary, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
