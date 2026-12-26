"""FEVEROUS (validation split): claims checked against Wikipedia sentences and tables.

Out of domain: general Wikipedia claims, not AI/ML. Every item carries
metadata["domain"] = "out-of-domain".

The Hugging Face copy holds element ids such as `Algebra_sentence_0` and
`Algebra_cell_0_1_1`, not their text. The text needs the FEVEROUS Wikipedia dump,
which is not loaded here, so every gold evidence item has text None. Sentences and
list items are text, cells are tables. Title, section and header nodes are context,
not evidence, and are left out.

Labels follow the ClassLabel order in the dataset's loading script. The test split
is unlabelled and is not offered.

Licence: CC BY-SA 3.0 (dataset card). The annotations also follow the Wikipedia
licence terms where those apply. Nothing is redistributed: the loader reads a local
copy fetched by the download script.
"""

import re
from collections.abc import Iterator, Sequence
from pathlib import Path
from typing import Any

import pyarrow.parquet as pq

from substantiate.domain.enums import Modality
from substantiate.evaluation.dataset import GoldEvidence, Question

DATASET = "feverous"
SPLIT = "validation"
OUT_OF_DOMAIN = "out-of-domain"
LABELS = ("SUPPORTS", "REFUTES", "NOT ENOUGH INFO")
_ELEMENT = re.compile(r"^(?P<page>.+)_(?P<kind>sentence|item|cell)_(?P<where>.+)$")
_MODALITY = {
    "sentence": Modality.TEXT,
    "item": Modality.TEXT,
    "cell": Modality.TABLE,
}


def _gold(evidence_sets: Sequence[dict[str, Any]]) -> tuple[GoldEvidence, ...]:
    seen: set[str] = set()
    gold: list[GoldEvidence] = []
    for evidence in evidence_sets:
        for node in evidence["content"]:
            if node in seen:
                continue
            seen.add(node)
            match = _ELEMENT.match(node)
            if match is None:
                continue
            gold.append(
                GoldEvidence(
                    source_id=match["page"],
                    locator=f"{match['kind']} {match['where']}",
                    modality=_MODALITY[match["kind"]],
                )
            )
    return tuple(gold)


class FeverousAdapter:
    """DatasetAdapter for FEVEROUS validation. Reads parquet; no model is called."""

    name = DATASET

    def __init__(self, root: Path) -> None:
        self._root = root

    def load(self, split: str) -> Iterator[Question]:
        if split != SPLIT:
            raise ValueError(
                f"unknown split {split!r}; the test split is unlabelled, use {SPLIT!r}"
            )
        files = sorted((self._root / "default" / SPLIT).glob("*.parquet"))
        if not files:
            raise FileNotFoundError(f"no FEVEROUS parquet under {self._root}")
        for path in files:
            for row in pq.read_table(path).to_pylist():
                yield Question(
                    id=str(row["id"]),
                    dataset=DATASET,
                    text=str(row["claim"]),
                    gold_evidence=_gold(row["evidence"]),
                    gold_answer=LABELS[int(row["label"])],
                    metadata={
                        "challenge": str(row["challenge"]),
                        "domain": OUT_OF_DOMAIN,
                    },
                )
