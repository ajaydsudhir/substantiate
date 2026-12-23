"""SciFact: text-only claim verification with rationale sentences (train and dev only).

Each claim names the documents that support or contradict it. The evidence is a
set of abstract sentences (the rationale). SUPPORT maps to supports and
CONTRADICT to contradicts, both direct (ADR 0007).

Claims with no evidence (NOT_ENOUGH_INFO in the paper) have no rationale to
pair with, so they are skipped here, not labelled insufficient. The test split
is refused: its labels are hidden, so it cannot score anything here.
"""

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from substantiate.evaluation.claim_pairs import LabelledPair, map_label
from substantiate.evaluation.dataset import GoldEvidence, Question

DATASET = "scifact"
SPLITS = {"train": "claims_train.jsonl", "dev": "claims_dev.jsonl"}


def _read_jsonl(path: Path) -> Iterator[dict[str, Any]]:
    with path.open(encoding="utf-8") as lines:
        for line in lines:
            if line.strip():
                yield json.loads(line)


def _corpus(root: Path) -> dict[str, list[str]]:
    """doc_id -> abstract sentences."""
    return {
        str(doc["doc_id"]): [str(s) for s in doc["abstract"]]
        for doc in _read_jsonl(root / "corpus.jsonl")
    }


def _check_split(split: str) -> str:
    if split == "test":
        raise ValueError("the SciFact test split has hidden labels and is not used")
    if split not in SPLITS:
        raise ValueError(f"unknown split {split!r}; use train or dev")
    return SPLITS[split]


def _rationale(abstract: list[str], sentences: list[int]) -> str:
    return " ".join(abstract[i] for i in sentences)


def pairs(root: Path, *, split: str) -> Iterator[LabelledPair]:
    """One pair per (claim, document, evidence entry) with a rationale."""
    filename = _check_split(split)
    corpus = _corpus(root)
    for claim in _read_jsonl(root / filename):
        for doc_id, entries in claim["evidence"].items():
            for number, entry in enumerate(entries):
                label = str(entry["label"])
                mapping = map_label(DATASET, label)
                sentences = [int(i) for i in entry["sentences"]]
                yield LabelledPair(
                    dataset=DATASET,
                    pair_id=f"{claim['id']}-{doc_id}-{number}",
                    claim=str(claim["claim"]),
                    gold=mapping.relationship,
                    source_label=label,
                    lossy=mapping.lossy,
                    evidence_kind="text",
                    evidence_ref=f"{doc_id}:{sentences}",
                    evidence_text=_rationale(corpus[str(doc_id)], sentences),
                )


def questions(root: Path, *, split: str) -> Iterator[Question]:
    """Claims with their rationale as gold evidence, for retrieval scoring."""
    filename = _check_split(split)
    corpus = _corpus(root)
    for claim in _read_jsonl(root / filename):
        if not claim["evidence"]:
            continue  # no rationale: nothing to retrieve
        gold = tuple(
            GoldEvidence(
                source_id=str(doc_id),
                locator=str(entry["sentences"]),
                text=_rationale(
                    corpus[str(doc_id)], [int(i) for i in entry["sentences"]]
                ),
            )
            for doc_id, entries in claim["evidence"].items()
            for entry in entries
        )
        yield Question(
            id=str(claim["id"]),
            dataset=DATASET,
            text=str(claim["claim"]),
            gold_evidence=gold,
        )
