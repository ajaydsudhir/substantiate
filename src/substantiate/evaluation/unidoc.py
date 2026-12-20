"""UniDoc-Bench adapter: one domain's parquet metadata, evaluation use only.

Licence: CC BY-NC 4.0, and the data was generated with GPT-4.1 under terms that
bar building competing models (ADR 0007). Scripts only; nothing is redistributed.
Page images are not read here. Gold evidence is the list of ground-truth page
image paths. Ids are "<domain>-<row>" because the dataset has no id column.
"""

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pyarrow.parquet as pq

from substantiate.evaluation.dataset import GoldEvidence, Question

DATASET = "unidoc-bench"
COLUMNS = [
    "question",
    "answer",
    "gt_image_paths",
    "question_type",
    "answer_type",
    "domain",
]


def load(root: Path, *, domain: str) -> Iterator[Question]:
    """Yield the questions of one domain, read from root/data/<domain>-*.parquet."""
    files = sorted((root / "data").glob(f"{domain}-*.parquet"))
    if not files:
        raise FileNotFoundError(
            f"no parquet file for domain {domain} in {root / 'data'}"
        )
    rows: list[dict[str, Any]] = []
    for file in files:
        rows.extend(pq.read_table(file, columns=COLUMNS).to_pylist())
    for index, row in enumerate(rows):
        evidence = tuple(
            GoldEvidence(source_id=str(path)) for path in (row["gt_image_paths"] or [])
        )
        yield Question(
            id=f"{domain}-{index}",
            dataset=f"{DATASET}:{domain}",
            text=str(row["question"]),
            gold_evidence=evidence,
            gold_answer=str(row["answer"]),
            metadata={
                "question_type": str(row["question_type"]),
                "answer_type": str(row["answer_type"]),
            },
        )
