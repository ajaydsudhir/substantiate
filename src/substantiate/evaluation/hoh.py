"""HoH-QAs: questions whose answer changed across Wikipedia snapshots.

Each record gives the latest answer and its evidence, plus earlier answers for the
same question (`outdated_infos`). The latest answer is the gold answer; the earlier
answers are kept in metadata so a check can see that a stale passage is a distractor.

Answer-date handling: `last_modified_time` is the snapshot date of the latest answer.
It is stored as `answer_date` (ISO date, YYYY-MM-DD). Its time part is dropped.

Ids: the release has no id column. An id is `hoh-<row index>` in file order, so it
stays stable only for the released file. Do not reuse ids from another release.

Gold evidence: one item, the latest evidence passage, with the article title as the
source id. The release gives text, so `text` is set.

Out of domain: Wikipedia facts, not AI/ML. Every item carries
metadata["domain"] = "out-of-domain" so no result can be read as in-domain.

Licence: Apache-2.0 on the Hugging Face card. The evidence is Wikipedia text
(CC BY-SA 4.0), which the card states. The data is read from a local copy
fetched by the download script; nothing is redistributed.
"""

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pyarrow.parquet as pq

from substantiate.evaluation.dataset import GoldEvidence, Question

DATASET = "hoh"
SPLIT = "train"  # the only split the release has
OUT_OF_DOMAIN = "out-of-domain"
FILENAME = "hoh_qas_240601_241201.parquet"


def _question(index: int, row: dict[str, Any]) -> Question:
    qid = f"hoh-{index}"
    for column in ("question", "answer", "evidence"):
        if not str(row[column]).strip():
            raise ValueError(f"{qid}: empty {column}")
    title = str(row["document"]["title"])
    outdated = [
        {
            "answer": str(item["answer"]),
            "date": str(item["last_modified_time"]),
            "evidence": str(item["evidence"]),
        }
        for item in row["outdated_infos"]
    ]
    return Question(
        id=qid,
        dataset=DATASET,
        text=str(row["question"]),
        gold_evidence=(GoldEvidence(source_id=title, text=str(row["evidence"])),),
        gold_answer=str(row["answer"]),
        answer_date=row["last_modified_time"].date().isoformat(),
        metadata={
            "domain": OUT_OF_DOMAIN,
            "document": title,
            "outdated_answers": json.dumps(outdated, ensure_ascii=False),
        },
    )


class HoHAdapter:
    """DatasetAdapter for HoH-QAs. `load` reads parquet; no model is called."""

    name = DATASET

    def __init__(self, root: Path) -> None:
        self._root = root

    def load(self, split: str) -> Iterator[Question]:
        if split != SPLIT:
            raise ValueError(f"unknown split {split!r}; use {SPLIT!r}")
        path = self._root / FILENAME
        if not path.exists():
            raise FileNotFoundError(f"no HoH parquet at {path}")
        for index, row in enumerate(pq.read_table(path).to_pylist()):
            yield _question(index, row)
