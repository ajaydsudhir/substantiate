"""MMDocRAG adapter: quote selection with hard negatives (evaluation use only).

Each JSONL record has a question, gold quote ids, and candidate quotes: text
quotes (`text_quotes`) and image quotes (`img_quotes`). Every candidate that is
not gold is a hard negative. Quote selection is scored against the gold ids.
Licence: the Hugging Face card says Apache-2.0, but the upstream repository says
CC BY-NC 4.0 and research use only. Treated as research-only (ADR 0007).
"""

import json
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from substantiate.evaluation.dataset import GoldEvidence, Question

DATASET = "mmdocrag"


@dataclass(frozen=True)
class QuoteSelectionItem:
    question: Question
    candidates: tuple[GoldEvidence, ...]


def _candidate(doc: str, quote: dict[str, Any]) -> GoldEvidence:
    text = (
        quote.get("text")
        if quote.get("type") == "text"
        else quote.get("img_description")
    )
    return GoldEvidence(
        source_id=f"{doc}#page{quote['page_id']}",
        locator=str(quote["quote_id"]),
        text=str(text) if text is not None else None,
    )


def items(path: Path) -> Iterator[QuoteSelectionItem]:
    """Yield one item per record in a MMDocRAG JSONL file."""
    with path.open(encoding="utf-8") as lines:
        for line in lines:
            if not line.strip():
                continue
            record = json.loads(line)
            doc = str(record["doc_name"])
            candidates = [
                _candidate(doc, quote)
                for quote in [*record["text_quotes"], *record["img_quotes"]]
            ]
            by_id = {c.locator: c for c in candidates}
            missing = [qid for qid in record["gold_quotes"] if qid not in by_id]
            if missing:
                raise ValueError(
                    f"record {record['q_id']}: gold not among candidates: {missing}"
                )
            question = Question(
                id=str(record["q_id"]),
                dataset=DATASET,
                text=str(record["question"]),
                gold_evidence=tuple(by_id[qid] for qid in record["gold_quotes"]),
                gold_answer=", ".join(str(a) for a in record["answer_short"]),
                metadata={"question_type": str(record["question_type"])},
            )
            yield QuoteSelectionItem(question=question, candidates=tuple(candidates))
