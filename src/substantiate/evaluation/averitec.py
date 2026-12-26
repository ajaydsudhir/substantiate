"""AVeriTeC (dev and train JSON): real-world claims checked against web sources.

Out of domain: fact-checks of news and social media claims, not AI/ML. Every item
carries metadata["domain"] = "out-of-domain".

Evidence: each annotated answer gives a source URL and the annotator's answer text.
The answer text is the annotator's own wording (abstractive or extractive), not a
quote from the page, and the page text is not in the JSON. Each answer without a
source URL is skipped. The claim label is the gold answer.

Licence: the official page links CC BY-NC 4.0, and the shared-task paper says the
same. The JSON's schema metadata says CC BY-SA 3.0. The stricter reading is used:
non-commercial, so this data stays offline and out of the public demo (ADR 0007).
The JSON must be fetched by hand from the official repository. Nothing is redistributed.
"""

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from substantiate.domain.enums import Modality
from substantiate.evaluation.dataset import GoldEvidence, Question

DATASET = "averitec"
SPLITS = ("train", "dev")
OUT_OF_DOMAIN = "out-of-domain"


class AveritecAdapter:
    """DatasetAdapter for AVeriTeC. Reads one JSON file per split; no model call."""

    name = DATASET

    def __init__(self, root: Path) -> None:
        self._root = root
        self.skipped: list[str] = []  # ids of answers that have no source url

    def load(self, split: str) -> Iterator[Question]:
        if split not in SPLITS:
            raise ValueError(f"unknown split {split!r}; use one of {SPLITS}")
        path = self._root / f"{split}.json"
        if not path.exists():
            raise FileNotFoundError(f"no AVeriTeC file at {path}")
        rows: list[dict[str, Any]] = json.loads(path.read_text(encoding="utf-8"))
        for index, row in enumerate(rows):
            item_id = f"{split}-{index}"
            gold: list[GoldEvidence] = []
            for q_number, question in enumerate(row["questions"], start=1):
                for a_number, answer in enumerate(question["answers"], start=1):
                    url = answer.get("source_url") or ""
                    if not url:
                        self.skipped.append(f"{item_id} q{q_number}.a{a_number}")
                        continue
                    gold.append(
                        GoldEvidence(
                            source_id=url,
                            locator=(
                                f"question {q_number}, answer {a_number} "
                                f"({answer['answer_type']})"
                            ),
                            text=str(answer["answer"]),
                            modality=Modality.TEXT,
                        )
                    )
            yield Question(
                id=item_id,
                dataset=DATASET,
                text=str(row["claim"]),
                gold_evidence=tuple(gold),
                gold_answer=str(row["label"]),
                metadata={"domain": OUT_OF_DOMAIN},
            )
