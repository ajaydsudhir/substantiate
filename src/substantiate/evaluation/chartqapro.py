"""ChartQAPro (test split, which carries answers): questions over charts.

Out of domain: charts from diverse public sources, not AI/ML. Every item carries
metadata["domain"] = "out-of-domain".

Evidence: the chart image (modality CHART, locator "chart image"). When the row
has a paragraph, that paragraph is also text evidence. The image bytes stay in the
parquet file for a later vision run.

Conversational items (more than one turn) are skipped and counted in `skipped`:
a later turn depends on the earlier ones, and one turn alone is not a fair question.

Licence: MIT (dataset card). Nothing is redistributed.
"""

from collections.abc import Iterator
from pathlib import Path

import pyarrow.parquet as pq

from substantiate.domain.enums import Modality
from substantiate.evaluation.dataset import GoldEvidence, Question

DATASET = "chartqapro"
SPLIT = "test"
OUT_OF_DOMAIN = "out-of-domain"


class ChartQAProAdapter:
    """DatasetAdapter for ChartQAPro. Reads parquet; no model is called."""

    name = DATASET

    def __init__(self, root: Path) -> None:
        self._root = root
        self.skipped: list[str] = []  # row indices of multi-turn items

    def load(self, split: str) -> Iterator[Question]:
        if split != SPLIT:
            raise ValueError(
                f"unknown split {split!r}; the released labels are {SPLIT!r}"
            )
        files = sorted((self._root / "data").glob("test-*.parquet"))
        if not files:
            raise FileNotFoundError(f"no ChartQAPro parquet under {self._root}")
        index = 0
        for path in files:
            for row in pq.read_table(path).to_pylist():
                key = str(index)
                index += 1
                if len(row["Question"]) != 1:
                    self.skipped.append(key)
                    continue
                gold = [
                    GoldEvidence(
                        source_id=f"{DATASET}/{key}",
                        locator="chart image",
                        modality=Modality.CHART,
                    )
                ]
                paragraph = str(row["Paragraph"] or "")
                if paragraph:
                    gold.append(
                        GoldEvidence(
                            source_id=f"{DATASET}/{key}",
                            locator="paragraph",
                            text=paragraph,
                            modality=Modality.TEXT,
                        )
                    )
                metadata = {
                    "question_type": str(row["Question Type"]),
                    "domain": OUT_OF_DOMAIN,
                }
                years = [str(y) for y in row["Year"] or [] if str(y) != "NO"]
                if years:
                    metadata["year"] = ",".join(years)
                yield Question(
                    id=key,
                    dataset=DATASET,
                    text=str(row["Question"][0]),
                    gold_evidence=tuple(gold),
                    gold_answer=str(row["Answer"][0]),
                    metadata=metadata,
                )
