"""QASPER: questions over NLP papers with evidence paragraphs.

Used for evidence retrieval, answer correctness and as the B-PQA paper corpus.

The raw JSON is keyed by paper id. Each question has several annotator answers.
The gold answer and evidence come from the first annotator who marked the
question answerable. A question that no annotator marked answerable is kept
with `answerable=false` and no gold answer, so negative cases are not lost.

Evidence strings that start with "FLOAT SELECTED" point to a figure or table
rather than a paragraph; they are dropped from the text evidence.

Licence: CC BY 4.0 (dataset card). The loader loads the raw files, because the
Hugging Face repository ships a loading script that current `datasets` does
not run (ADR 0007 notes, spikes/README.md section 32).
"""

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from substantiate.evaluation.dataset import GoldEvidence, Question

DATASET = "qasper"
SPLITS = {
    "train": "qasper-train-v0.3.json",
    "dev": "qasper-dev-v0.3.json",
    "test": "qasper-test-v0.3.json",
}
FLOAT_PREFIX = "FLOAT SELECTED"


def _read_split(root: Path, split: str) -> dict[str, Any]:
    if split not in SPLITS:
        raise ValueError(f"unknown split {split!r}; use one of {sorted(SPLITS)}")
    return json.loads((root / SPLITS[split]).read_text(encoding="utf-8"))


def paper_paragraphs(paper: dict[str, Any]) -> list[str]:
    """Every paragraph of a paper in reading order (the corpus for B-PQA)."""
    return [
        paragraph
        for section in paper["full_text"]
        for paragraph in section["paragraphs"]
    ]


def _gold_answer(answer: dict[str, Any]) -> str | None:
    if answer["free_form_answer"]:
        return str(answer["free_form_answer"])
    if answer["extractive_spans"]:
        return "; ".join(str(span) for span in answer["extractive_spans"])
    if answer["yes_no"] is not None:
        return "Yes" if answer["yes_no"] else "No"
    return None


def _first_answerable(annotations: list[dict[str, Any]]) -> dict[str, Any] | None:
    for annotation in annotations:
        if not annotation["answer"]["unanswerable"]:
            return annotation["answer"]
    return None


class QasperAdapter:
    """DatasetAdapter for QASPER. `load` reads the split files; no model is called."""

    name = DATASET

    def __init__(self, root: Path) -> None:
        self._root = root

    def load(self, split: str) -> Iterator[Question]:
        for paper_id, paper in _read_split(self._root, split).items():
            for qa in paper["qas"]:
                answer = _first_answerable(qa["answers"])
                if answer is None:
                    yield Question(
                        id=str(qa["question_id"]),
                        dataset=DATASET,
                        text=str(qa["question"]),
                        metadata={"paper_id": paper_id, "answerable": "false"},
                    )
                    continue
                evidence = tuple(
                    GoldEvidence(source_id=paper_id, text=str(text))
                    for text in answer["evidence"]
                    if not str(text).startswith(FLOAT_PREFIX)
                )
                yield Question(
                    id=str(qa["question_id"]),
                    dataset=DATASET,
                    text=str(qa["question"]),
                    gold_evidence=evidence,
                    gold_answer=_gold_answer(answer),
                    metadata={"paper_id": paper_id, "answerable": "true"},
                )

    def papers(self, split: str) -> dict[str, list[str]]:
        """paper id -> paragraphs, for building the paper corpus."""
        return {
            paper_id: paper_paragraphs(paper)
            for paper_id, paper in _read_split(self._root, split).items()
        }
