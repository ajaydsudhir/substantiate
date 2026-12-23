"""SciVer: multimodal scientific claim verification (valset and testset).

Each record holds a claim and a label. For direct and analytical claims the
evidence is one image (a table or chart). Parallel and sequential claims reference
two evidence items (item1 and item2). The label is a boolean:
True means the claim is the origin statement, False means it is a perturbed
statement. The mapping and its lossy flag are in ADR 0007.

Both splits are public with labels (the testset is not hidden), so calibration
results must say so. Table evidence has a text form: each paper file holds the
table HTML keyed by table number, and an item is a table when its `item` value is
a table number. A claim gets `evidence_text` only when every evidence item is a
table found in its paper. Charts are image-only and keep `evidence_text` None.
"""

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from substantiate.evaluation.claim_pairs import LabelledPair, map_label

DATASET = "sciver"
SPLIT_FILES = {"valset": "valset.json", "testset": "testset.json"}
# Parallel and sequential claims both reference two evidence items (checked on the
# release: item1, item2 and their paths are present for both types).
SINGLE_EVIDENCE = frozenset({"direct", "analytical"})


def _label_text(label: bool) -> str:
    return "True" if label else "False"


def _check_statement(record: dict[str, Any]) -> None:
    """The claim is the origin statement when True, the perturbed one when False."""
    expected = (
        record["origin_statement"] if record["label"] else record["perturbed_statement"]
    )
    if record["claim"] != expected:
        raise ValueError(
            f"record {record.get('id', '?')}: claim does not match its label"
        )


def _table_html(
    root: Path, cache: dict[str, dict[str, Any]], paper_path: str, item: Any
) -> str | None:
    """HTML of one table item, or None when the item is not a table in its paper."""
    name = Path(paper_path).name
    if name not in cache:
        cache[name] = json.loads((root / "papers" / name).read_text(encoding="utf-8"))
    key = str(item)
    if not key.isdigit():
        return None
    entry = cache[name].get("tables", {}).get(key)
    return str(entry["table_html"]) if entry else None


def pairs(root: Path, *, split: str) -> Iterator[LabelledPair]:
    """Yield one pair per record. Parallel and sequential records list both items."""
    if split not in SPLIT_FILES:
        raise ValueError(f"unknown split {split!r}; use valset or testset")
    records = json.loads((root / SPLIT_FILES[split]).read_text(encoding="utf-8"))
    cache: dict[str, dict[str, Any]] = {}
    for index, record in enumerate(records):
        _check_statement(record)
        mapping = map_label(DATASET, _label_text(bool(record["label"])))
        claim_type = str(record["claim_type"])
        if claim_type in SINGLE_EVIDENCE:
            evidence_kind = str(record["type"])
            evidence_ref = str(record["image_path"])
            items = [(record["item"], evidence_kind)]
        else:
            # Both items are needed to check the claim, so both are kept.
            evidence_kind = "multi"
            evidence_ref = f"{record['item1_path']} | {record['item2_path']}"
            items = [
                (record["item1"], record["item1_type"]),
                (record["item2"], record["item2_type"]),
            ]
        texts = [
            _table_html(root, cache, str(record["paper_path"]), item)
            if kind == "table"
            else None
            for item, kind in items
        ]
        found = [t for t in texts if t is not None]
        text = "\n".join(found) if len(found) == len(texts) else None
        yield LabelledPair(
            dataset=DATASET,
            pair_id=f"{split}-{index}",
            claim=str(record["claim"]),
            gold=mapping.relationship,
            source_label=_label_text(bool(record["label"])),
            lossy=mapping.lossy,
            evidence_kind=evidence_kind,
            evidence_ref=evidence_ref,
            evidence_text=text,
        )
