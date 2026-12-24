"""FreshQA: questions whose answer changes over time (temporal relevance).

The data is a Google Sheet, exported to CSV by the download script. The export
starts with three banner rows; the header is on the third line. Each row has a
question, a split (TEST or DEV), up to ten answers, and source URLs.

Answer-date handling: `effective_year` is the year the answer holds, as text
("before 2022", "2025"). The sheet has no full dates, so `answer_date` stays
None and the year is kept in metadata["effective_year"]. A temporal check must
use that year window, not a day. A full ISO date would be used as `answer_date`
if one appears in a later sheet.

Accepted answers: any one of the listed answers is correct. They are joined by
" | " into gold_answer, which means "any of these", not "all of these".

Gold evidence: the source URLs with their fragment (#...) removed. The sheet
gives no quoted passage, so `text` is None. Non-URL entries such as "N/A" are
skipped.

Licence: the code is Apache-2.0. The data has no licence; the maintainers ask
for corrections by comment or email (spikes/README.md section 32a). Keep a
dated snapshot and do not redistribute it.
"""

import csv
from collections.abc import Iterator
from pathlib import Path

from substantiate.evaluation.dataset import GoldEvidence, Question

DATASET = "freshqa"
FILENAME = "freshqa.csv"
HEADER_LINE = 3  # the banner rows above the header are skipped
SPLITS = {"test": "TEST", "dev": "DEV"}
ANSWER_COLUMNS = tuple(f"answer_{n}" for n in range(10))


def _rows(root: Path) -> Iterator[dict[str, str]]:
    with (root / FILENAME).open(encoding="utf-8", newline="") as handle:
        for _ in range(HEADER_LINE - 1):
            next(handle)
        yield from csv.DictReader(handle)


def _sources(raw: str) -> tuple[GoldEvidence, ...]:
    evidence = []
    for line in raw.splitlines():
        url = line.strip()
        if not url.startswith("http"):
            continue
        evidence.append(GoldEvidence(source_id=url.split("#", 1)[0]))
    return tuple(evidence)


def _question(row: dict[str, str]) -> Question:
    qid = row["id"]
    answers = [row[c].strip() for c in ANSWER_COLUMNS if row[c].strip()]
    if not answers:
        raise ValueError(f"question {qid}: no answer")
    year = row["effective_year"].strip()
    return Question(
        id=qid,
        dataset=DATASET,
        text=row["question"],
        gold_evidence=_sources(row["source"]),
        gold_answer=" | ".join(answers),
        answer_date=None,
        metadata={
            "effective_year": year,
            "false_premise": row["false_premise"],
            "num_hops": row["num_hops"],
            "fact_type": row["fact_type"],
            "next_review": row["next_review"],
        },
    )


class FreshQAAdapter:
    """DatasetAdapter for FreshQA. `load` reads the CSV; no model is called."""

    name = DATASET

    def __init__(self, root: Path) -> None:
        self._root = root

    def load(self, split: str) -> Iterator[Question]:
        if split not in SPLITS:
            raise ValueError(f"unknown split {split!r}; use one of {sorted(SPLITS)}")
        wanted = SPLITS[split]
        for row in _rows(self._root):
            if row["split"] == wanted:
                yield _question(row)
