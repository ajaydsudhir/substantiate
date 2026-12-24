"""PAT-Questions: present-anchored questions whose answers change with Wikidata.

The file is keyed by question text. Each item has the question, the Wikidata
subject, the text answers, the answer annotations (ID and label), the
relations, the template and a uniq_id. Multi-hop items also have intermediate
entities.

Present-anchored dates: each snapshot folder is the Wikidata state on one day.
Its answers are true only on that day, so `answer_date` is set from the
snapshot (README: Dec2021 is 30 December 2021, Dec2023 is 30 December 2023).
March2024 has no day in the README, so it is refused until its date is checked.

Multi-valued answers are distinct set members (several coaches, several heads
of government), not aliases. gold_answer joins every annotated answer with
"; ", and the judge must treat the set as a whole. 122 single-hop and 502
multi-hop items have more than one.

Licence: the repository has no licence. Decision in ADR 0007: PAT-Questions is
dropped. This loader exists because commit 198 asks for it. It reads a local
copy that the owner places under data/raw; the download script does not fetch
it, and no data is redistributed.
"""

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from substantiate.evaluation.dataset import Question

DATASET = "pat-questions"
SNAPSHOT_DATES = {"Dec2021": "2021-12-30", "Dec2023": "2023-12-30"}
SPLIT_FILES = {"single": "PAT-singlehop.json", "multi": "PAT-multihop.json"}


def _question(snapshot: str, item: dict[str, Any]) -> Question:
    answers = [str(a).strip() for a in item["text answers"] if str(a).strip()]
    if not answers:
        raise ValueError(f"question {item['uniq_id']}: no answer")
    return Question(
        id=f"{snapshot}-{item['uniq_id']}",
        dataset=DATASET,
        text=str(item["question"]),
        gold_answer="; ".join(answers),
        answer_date=SNAPSHOT_DATES[snapshot],
        metadata={
            "snapshot": snapshot,
            "template": str(item["template"]),
            "relations": " ".join(str(r) for r in item["relations"]),
            "answer_count": str(len(answers)),
            "answer_ids": " ".join(str(a["ID"]) for a in item["answer annotations"]),
            "hops": "multi" if "intermediate entities" in item else "single",
        },
    )


class PatQuestionsAdapter:
    """DatasetAdapter for one PAT-Questions snapshot. Reads a local copy only."""

    name = DATASET

    def __init__(self, root: Path, *, snapshot: str) -> None:
        if snapshot not in SNAPSHOT_DATES:
            raise ValueError(
                f"snapshot {snapshot!r} has no checked date; use one of "
                f"{sorted(SNAPSHOT_DATES)}"
            )
        self._root = root
        self._snapshot = snapshot

    def load(self, split: str) -> Iterator[Question]:
        if split not in SPLIT_FILES:
            raise ValueError(
                f"unknown split {split!r}; use one of {sorted(SPLIT_FILES)}"
            )
        path = self._root / self._snapshot / SPLIT_FILES[split]
        items: dict[str, dict[str, Any]] = json.loads(path.read_text(encoding="utf-8"))
        for item in items.values():
            yield _question(self._snapshot, item)
