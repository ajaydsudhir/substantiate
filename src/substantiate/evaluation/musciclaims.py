"""MuSciClaims: claims about figures in physics, chemistry and biology papers.

Only the test split is released (test_set.jsonl, 1,515 rows, 505 base claims).
Labels are SUPPORT, CONTRADICT and NEUTRAL (label_3class). SUPPORT maps to
supports and CONTRADICT to contradicts, lossy because each contradicting claim
is an edited copy of a supporting one (ADR 0007 treatment). NEUTRAL has no
relationship type in the six-type set and is skipped, not labelled.

Evidence is the figure image only, so `evidence_text` is None and the text
verifier skips these pairs. The dataset has no licence tag and is out of domain,
so ADR 0007 keeps it out of calibration. This loader exists so that the claim
can be checked if that decision changes; it is not used in the reported results.
"""

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from substantiate.evaluation.claim_pairs import LabelledPair, map_label

DATASET = "musciclaims"
FILE = "test_set.jsonl"


def pairs(root: Path) -> Iterator[LabelledPair]:
    """One pair per row whose label has a relationship type. `root` holds FILE."""
    with (root / FILE).open(encoding="utf-8") as lines:
        for line in lines:
            if not line.strip():
                continue
            row: dict[str, Any] = json.loads(line)
            label = str(row["label_3class"])
            if label == "NEUTRAL":
                continue
            mapping = map_label(DATASET, label)
            yield LabelledPair(
                dataset=DATASET,
                pair_id=str(row["claim_id"]),
                claim=str(row["claim_text"]),
                gold=mapping.relationship,
                source_label=label,
                lossy=mapping.lossy,
                evidence_kind="figure",
                evidence_ref=str(row["associated_figure_filepath"]),
            )
