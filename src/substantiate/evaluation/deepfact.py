"""DeepFact-Bench (test split, v1.0.0): claim-level factuality labels for deep research
reports. Supplementary, out of domain: the reports cover control theory, environmental
engineering, education, public health and related fields, not AI/ML. Every item carries
metadata["domain"] = "out-of-domain".

What an item is: one sentence from a report and a gold verdict from `human_verdict`
(`supported`, `contradictory` or `inconclusive`), made by PhD-level domain specialists.
The sentence is a claim to verify, not a question. Callers must read `text` as a claim.

Gold evidence: the release has none (no source URLs or passages), so `gold_evidence`
is empty. Items cannot score evidence retrieval, only the verdict.

Licence: MIT (Hugging Face dataset card). The file is read from a local copy; nothing
is redistributed.
"""

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from substantiate.evaluation.dataset import Question

DATASET = "deepfact"
SPLIT = "test"
OUT_OF_DOMAIN = "out-of-domain"
VERDICTS = frozenset({"supported", "contradictory", "inconclusive"})


class DeepFactAdapter:
    """DatasetAdapter for DeepFact-Bench. Reads one JSON file; no model is called."""

    name = DATASET

    def __init__(self, path: Path) -> None:
        self._path = path

    def load(self, split: str) -> Iterator[Question]:
        if split != SPLIT:
            raise ValueError(
                f"unknown split {split!r}; DeepFact-Bench has only {SPLIT!r}"
            )
        if not self._path.is_file():
            raise FileNotFoundError(f"no DeepFact-Bench file at {self._path}")
        rows: list[dict[str, Any]] = json.loads(self._path.read_text(encoding="utf-8"))
        seen: set[str] = set()
        for row in rows:
            question = _question(row)
            if question.id in seen:
                raise ValueError(f"duplicate DeepFact-Bench item {question.id!r}")
            seen.add(question.id)
            yield question


def _question(row: dict[str, Any]) -> Question:
    verdict = row.get("human_verdict")
    if verdict not in VERDICTS:
        item = f"{row.get('report_id')}:{row.get('sentence_idx')}"
        raise ValueError(f"item {item} has verdict {verdict!r}")
    return Question(
        id=f"{row['report_id']}:{row['sentence_idx']}",
        dataset=DATASET,
        text=str(row["sentence"]),
        gold_answer=str(verdict),
        metadata={
            "domain": OUT_OF_DOMAIN,
            "report_id": str(row["report_id"]),
            "report_domain": str(row["domain"]),
            "sampled": str(row["sampled"]),
        },
    )
