"""LAB-Bench multimodal subsets: FigQA (figures) and TableQA (tables).

Out of domain: biology and science questions, not AI/ML. Every item carries
metadata["domain"] = "out-of-domain".

Evidence is an image: each figure (FigQA) or table (TableQA) is a GoldEvidence with
the matching modality and the image file name as its locator. The image bytes stay in
the parquet file. A vision run, in a later step, reads them from there.

The question carries the multiple-choice options in metadata["distractors"]. The
canary string in every row is never read into a Question, so it cannot reach a prompt.

Licence: CC BY-SA 4.0 (dataset card). The public release holds about 80% of the
benchmark; the rest is a private test split. Some FigQA figures were replaced for
licence reasons. Nothing is redistributed.
"""

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pyarrow.parquet as pq

from substantiate.domain.enums import Modality
from substantiate.evaluation.dataset import GoldEvidence, Question

OUT_OF_DOMAIN = "out-of-domain"
SPLIT = "public"
FILE = "train-00000-of-00001.parquet"
# subset -> (folder, column with the image path, column type, evidence modality)
SUBSETS: dict[str, tuple[str, str, Modality]] = {
    "figqa": ("FigQA", "figure-path", Modality.FIGURE),
    "tableqa": ("TableQA", "table-path", Modality.TABLE),
}


def _paths(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        return [value]
    return [str(item) for item in value]


class LabBenchAdapter:
    """DatasetAdapter for one LAB-Bench multimodal subset. Reads parquet only."""

    def __init__(self, root: Path, subset: str) -> None:
        if subset not in SUBSETS:
            raise ValueError(f"unknown subset {subset!r}; use one of {sorted(SUBSETS)}")
        self.name = f"labbench-{subset}"
        self._root = root
        self._folder, self._column, self._modality = SUBSETS[subset]

    def load(self, split: str) -> Iterator[Question]:
        if split != SPLIT:
            raise ValueError(
                f"unknown split {split!r}; the public release is {SPLIT!r}"
            )
        path = self._root / self._folder / FILE
        if not path.exists():
            raise FileNotFoundError(f"no LAB-Bench file at {path}")
        for row in pq.read_table(path).to_pylist():
            yield Question(
                id=str(row["id"]),
                dataset=self.name,
                text=str(row["question"]),
                gold_evidence=tuple(
                    GoldEvidence(
                        source_id=str(row["source"]),
                        locator=Path(image).name,
                        modality=self._modality,
                    )
                    for image in _paths(row[self._column])
                ),
                gold_answer=str(row["ideal"]),
                metadata={
                    "subtask": str(row["subtask"]),
                    "distractors": "|".join(str(d) for d in row["distractors"]),
                    "domain": OUT_OF_DOMAIN,
                },
            )
