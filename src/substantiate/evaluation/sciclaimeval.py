"""SciClaimEval shared-task dev set: claim verification (task 1) and evidence
selection (task 2).

Task 1 pairs a claim with one table or figure and labels it Supported or
Refuted. Refuted maps to contradicts, which is lossy (ADR 0007). Task 2 asks
which of two evidence items a claim is about; it is a separate task with its own
accuracy metric and is not mapped to relationship types.

Samples carry their own licence. Non-commercial samples (`NC` in the licence
name) are kept for offline evaluation and must not reach a public demo.

Format: the field names come from the dataset card and the shared-task README.
The layout of the release files (a JSON array of records) is not yet confirmed
on a real download; the loaders are tested on fixtures that follow the card.
"""

import json
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from substantiate.evaluation.claim_pairs import LabelledPair, map_label

DATASET = "sciclaimeval"
TASK1_FILE = "dev_task1_release.json"
TASK2_FILE = "dev_task2_release.json"


@dataclass(frozen=True)
class EvidenceChoice:
    """Task 2: which of two evidence items the claim is about."""

    sample_id: str
    claim: str
    evidence_1: str
    evidence_2: str
    answer: str  # "evidence_id_1" or "evidence_id_2"


def _read_records(path: Path) -> list[dict[str, Any]]:
    records = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(records, list):
        raise ValueError(f"{path} must hold a JSON array of records")
    return records


def _table_text(data_root: Path, record: dict[str, Any]) -> str | None:
    """A table's LaTeX or HTML rendering, when the record points to one."""
    original = record.get("evi_path_original")
    if record.get("evi_type") != "table" or not original:
        return None
    path = data_root / original
    return path.read_text(encoding="utf-8") if path.exists() else None


def is_demo_safe(license_name: str | None) -> bool:
    """False for non-commercial samples, which stay offline (ADR 0007)."""
    return not (license_name and "NC" in license_name)


def pairs(data_root: Path) -> Iterator[LabelledPair]:
    """Task 1 as labelled pairs. `data_root` is the folder holding the release files."""
    for record in _read_records(data_root / TASK1_FILE):
        mapping = map_label(DATASET, str(record["label"]))
        yield LabelledPair(
            dataset=DATASET,
            pair_id=str(record["claim_id"]),
            claim=str(record["claim"]),
            gold=mapping.relationship,
            source_label=str(record["label"]),
            lossy=mapping.lossy,
            evidence_kind=str(record["evi_type"]),
            evidence_ref=str(record["evi_path"]),
            evidence_text=_table_text(data_root, record),
            license_name=record.get("license_name"),
        )


def evidence_choices(data_root: Path) -> Iterator[EvidenceChoice]:
    """Task 2 items. Kept apart from `pairs` because the label is not a relationship."""
    for record in _read_records(data_root / TASK2_FILE):
        answer = str(record["label"])
        if answer not in ("evidence_id_1", "evidence_id_2"):
            raise ValueError(f"sample {record['sample_id']}: bad answer {answer!r}")
        yield EvidenceChoice(
            sample_id=str(record["sample_id"]),
            claim=str(record["claim"]),
            evidence_1=str(record["evidence_id_1"]),
            evidence_2=str(record["evidence_id_2"]),
            answer=answer,
        )
