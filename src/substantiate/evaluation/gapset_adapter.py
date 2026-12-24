"""Gap set adapter: loads verified items with credibility and corroboration labels.

Reads `data/gapset/items.jsonl`, written after the hand check in commit 201. The
loader refuses any row whose status is not "verified", so a model draft cannot
be scored as a benchmark item. The only split is "verified".

Labels added as metadata (they are not gold answers):
- credibility: the best source tier among the item's evidence, in the order
  primary, secondary, tertiary, unrated.
- corroboration: the number of distinct lineages among the evidence. Entries
  that share a lineage count once (the independence rule, domain.independence).
- sufficient: "true" when corroboration reaches required_independent_sources.

No model is called here.
"""

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from substantiate.domain.enums import AnswerStatus, SourceTier
from substantiate.domain.independence import lineage_key
from substantiate.evaluation.dataset import GoldEvidence, Question

DATASET = "gapset"
SPLIT = "verified"
TIER_ORDER = (
    SourceTier.PRIMARY,
    SourceTier.SECONDARY,
    SourceTier.TERTIARY,
    SourceTier.UNRATED,
)


def _best_tier(tiers: list[SourceTier]) -> SourceTier:
    return min(tiers, key=TIER_ORDER.index)


def _question(row: dict[str, Any]) -> Question:
    qid = str(row["id"])
    evidence = row["gold_evidence"]
    if not evidence:
        raise ValueError(f"item {qid}: no gold evidence")
    tiers: list[SourceTier] = []
    lineages: set[str] = set()
    gold: list[GoldEvidence] = []
    for entry in evidence:
        if not str(entry["text"]).strip():
            raise ValueError(f"item {qid}: evidence without a quote")
        tiers.append(SourceTier(entry["tier"]))
        lineages.add(lineage_key(str(entry["lineage"])))
        gold.append(
            GoldEvidence(source_id=str(entry["source_id"]), text=str(entry["text"]))
        )
    required = int(row["required_independent_sources"])
    if required < 1:
        raise ValueError(f"item {qid}: required_independent_sources must be >= 1")
    status = AnswerStatus(row["answer_status"])
    return Question(
        id=qid,
        dataset=DATASET,
        text=str(row["question"]),
        gold_evidence=tuple(gold),
        gold_answer=str(row["gold_answer"]),
        answer_date=str(row["answer_date"]),
        metadata={
            "topic": str(row["topic"]),
            "answer_status": status.value,
            "credibility": _best_tier(tiers).value,
            "corroboration": str(len(lineages)),
            "required_sources": str(required),
            "sufficient": str(len(lineages) >= required).lower(),
        },
    )


class GapSetAdapter:
    """DatasetAdapter for the verified gap set. Reads one JSON object per line."""

    name = DATASET

    def __init__(self, path: Path) -> None:
        self._path = path

    def load(self, split: str) -> Iterator[Question]:
        if split != SPLIT:
            raise ValueError(f"unknown split {split!r}; the gap set has only {SPLIT!r}")
        for line in self._path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            row = json.loads(line)
            if row.get("status") != "verified":
                raise ValueError(
                    f"item {row.get('id')}: status is {row.get('status')!r}, "
                    "only verified items are loaded"
                )
            yield _question(row)
