"""HotpotQA (distractor setting, validation split): supplementary multi-hop questions.

Out of domain: general Wikipedia questions, not AI/ML. Every item carries
metadata["domain"] = "out-of-domain" so no result can be read as in-domain.

Gold evidence: each supporting fact (title, sentence index) is resolved to its
sentence in the context. A question with a fact that does not resolve is left
out and its id is kept in `skipped`, so the caller can report it. The validation
split has one such question (a sentence index of 902 in a 5-sentence paragraph),
and keeping it would score retrieval against a wrong gold set.

Question type (bridge or comparison) and difficulty level go in metadata.
The test split has hidden labels and is not offered.

Licence: CC BY-SA 4.0 (Hugging Face dataset card). The data is read from a local
copy fetched by the download script; nothing is redistributed.
"""

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pyarrow.parquet as pq

from substantiate.evaluation.dataset import GoldEvidence, Question

DATASET = "hotpotqa"
SPLIT = "validation"
OUT_OF_DOMAIN = "out-of-domain"


class UnresolvedFact(ValueError):
    """A supporting fact names a title or sentence that the context does not have."""


def _evidence(
    titles: list[str], sentences: list[list[str]], facts: dict[str, list[Any]]
) -> tuple[GoldEvidence, ...]:
    by_title = dict(zip(titles, sentences, strict=True))
    gold = []
    for title, sent_id in zip(facts["title"], facts["sent_id"], strict=True):
        title = str(title)
        if title not in by_title:
            raise UnresolvedFact(f"supporting fact title not in context: {title!r}")
        index = int(sent_id)
        body = by_title[title]
        if not 0 <= index < len(body):
            raise UnresolvedFact(f"sentence {index} missing from {title!r}")
        gold.append(
            GoldEvidence(source_id=title, locator=f"sentence {index}", text=body[index])
        )
    return tuple(gold)


class HotpotQAAdapter:
    """DatasetAdapter for HotpotQA validation. Reads parquet; no model is called."""

    name = DATASET

    def __init__(self, root: Path) -> None:
        self._root = root
        self.skipped: list[str] = []  # ids left out because a fact did not resolve

    def load(self, split: str) -> Iterator[Question]:
        if split != SPLIT:
            raise ValueError(
                f"unknown split {split!r}; the test split has hidden labels, "
                f"use {SPLIT!r}"
            )
        files = sorted((self._root / "distractor" / SPLIT).glob("*.parquet"))
        if not files:
            raise FileNotFoundError(f"no HotpotQA parquet under {self._root}")
        for path in files:
            yield from self._read(path)

    def _read(self, path: Path) -> Iterator[Question]:
        for row in pq.read_table(path).to_pylist():
            context = row["context"]
            try:
                gold = _evidence(
                    list(context["title"]),
                    [list(s) for s in context["sentences"]],
                    row["supporting_facts"],
                )
            except UnresolvedFact:
                self.skipped.append(str(row["id"]))
                continue
            yield Question(
                id=str(row["id"]),
                dataset=DATASET,
                text=str(row["question"]),
                gold_evidence=gold,
                gold_answer=str(row["answer"]),
                metadata={
                    "type": str(row["type"]),
                    "level": str(row["level"]),
                    "domain": OUT_OF_DOMAIN,
                },
            )
