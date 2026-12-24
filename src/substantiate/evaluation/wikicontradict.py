"""WikiContradict: questions answered by two passages that disagree.

Each row pairs a question with two Wikipedia passages (context1, context2) that
give different answers (answer1, answer2). The reference answer lists both,
joined by "|" in the source file. Here it is joined by "; ", so the gold answer
keeps both sides of the conflict.

Label mapping (metadata, not used to score answers):
- contradictType "Explicit" -> conflict "explicit"
- contradictType "Implicit (reasoning required)" -> conflict "implicit"
- samepassage "Same" -> same_passage "true"; "Different" -> "false"

The file gives one article URL per row, so both passages share that source id.
Passages are told apart by locator (context1, context2).

Licence: MIT (dataset card; the Hugging Face repository moved from ibm/ to
ibm-research/). The loader reads a local copy fetched by the download script.
The only split is "full"; there is no held-out split to protect.
"""

import csv
from collections.abc import Iterator
from pathlib import Path

from substantiate.evaluation.dataset import GoldEvidence, Question

DATASET = "wikicontradict"
FILENAME = "WikiContradict_dataset_v1_rag_qa.csv"
SPLIT = "full"
CONFLICT_LABELS = {
    "Explicit": "explicit",
    "Implicit (reasoning required)": "implicit",
}
SAME_PASSAGE = {"Same": "true", "Different": "false"}


def _rows(root: Path) -> Iterator[dict[str, str]]:
    with (root / FILENAME).open(encoding="utf-8", newline="") as handle:
        yield from csv.DictReader(handle)


def _question(row: dict[str, str]) -> Question:
    qid = row["question_ID"]
    if row["contradictType"] not in CONFLICT_LABELS:
        raise ValueError(f"question {qid}: unknown contradictType")
    if row["samepassage"] not in SAME_PASSAGE:
        raise ValueError(f"question {qid}: unknown samepassage")
    for column in ("context1", "context2", "question", "url"):
        if not row[column].strip():
            raise ValueError(f"question {qid}: empty {column}")
    url = row["url"]
    gold = (
        GoldEvidence(source_id=url, locator="context1", text=row["context1"]),
        GoldEvidence(source_id=url, locator="context2", text=row["context2"]),
    )
    return Question(
        id=qid,
        dataset=DATASET,
        text=row["question"],
        gold_evidence=gold,
        gold_answer="; ".join(
            part.strip() for part in row["ref_answer"].split("|") if part.strip()
        ),
        metadata={
            "conflict": CONFLICT_LABELS[row["contradictType"]],
            "same_passage": SAME_PASSAGE[row["samepassage"]],
            "answer1": row["answer1"],
            "answer2": row["answer2"],
            "article": row["WikipediaArticleTitle"],
        },
    )


class WikiContradictAdapter:
    """DatasetAdapter for WikiContradict. `load` reads the CSV; no model is called."""

    name = DATASET

    def __init__(self, root: Path) -> None:
        self._root = root

    def load(self, split: str) -> Iterator[Question]:
        if split != SPLIT:
            raise ValueError(f"unknown split {split!r}; the dataset has only {SPLIT!r}")
        for row in _rows(self._root):
            yield _question(row)
