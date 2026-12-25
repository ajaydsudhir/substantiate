"""MMDocRAG adapter: quote selection with hard negatives (evaluation use only).

Each JSONL record has a question, gold quote ids, and candidate quotes: text
quotes (`text_quotes`) and image quotes (`img_quotes`). Every candidate that is
not gold is a hard negative. Quote selection is scored against the gold ids.
Licence: the Hugging Face card says Apache-2.0, but the upstream repository says
CC BY-NC 4.0 and research use only. Treated as research-only (ADR 0007).
"""

import json
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from substantiate.evaluation.citation import citation_scores
from substantiate.evaluation.dataset import GoldEvidence, Question

DATASET = "mmdocrag"

# Turns an image into text. An OCR engine or a vision model fits this shape.
ImageRender = Callable[[Path], str]


@dataclass(frozen=True)
class Renderings:
    """One quote as a selector may see it. None means that rendering was not made.

    `text` is the quote text, or the dataset's description of an image. `ocr` and
    `vlm` are read from the image of an image quote; text quotes have neither.
    """

    text: str | None
    ocr: str | None = None
    vlm: str | None = None


@dataclass(frozen=True)
class QuoteSelectionItem:
    question: Question
    candidates: tuple[GoldEvidence, ...]
    renderings: Mapping[str, Renderings]  # by quote id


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


def _rendering(
    quote: dict[str, Any],
    candidate: GoldEvidence,
    image_dir: Path | None,
    ocr: ImageRender | None,
    vlm: ImageRender | None,
) -> Renderings:
    if quote.get("type") == "text" or image_dir is None:
        return Renderings(text=candidate.text)
    image = image_dir / str(quote["img_path"])
    return Renderings(
        text=candidate.text,
        ocr=ocr(image) if ocr is not None else None,
        vlm=vlm(image) if vlm is not None else None,
    )


def items(
    path: Path,
    *,
    image_dir: Path | None = None,
    ocr: ImageRender | None = None,
    vlm: ImageRender | None = None,
) -> Iterator[QuoteSelectionItem]:
    """Yield one item per record in a MMDocRAG JSONL file.

    `ocr` and `vlm` render each image quote from `image_dir`. Without them the
    renderings are not made and recorded as None, so no model is called.
    """
    if (ocr is not None or vlm is not None) and image_dir is None:
        raise ValueError("image_dir is needed to render images with ocr or vlm")
    with path.open(encoding="utf-8") as lines:
        for line in lines:
            if not line.strip():
                continue
            record = json.loads(line)
            doc = str(record["doc_name"])
            quotes = [*record["text_quotes"], *record["img_quotes"]]
            candidates = [_candidate(doc, quote) for quote in quotes]
            renderings = {
                str(quote["quote_id"]): _rendering(
                    quote, candidate, image_dir, ocr, vlm
                )
                for quote, candidate in zip(quotes, candidates, strict=True)
            }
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
            yield QuoteSelectionItem(
                question=question,
                candidates=tuple(candidates),
                renderings=renderings,
            )


def quote_selection_f1(selected: set[str], gold: set[str]) -> float:
    """F1 of the quote ids a selector picked against the gold quote ids.

    Precision and recall follow the citation conventions (citation.py): no selection
    gives precision 0.0 unless there is no gold; no gold gives recall 1.0.
    """
    scores = citation_scores(selected, gold)
    total = scores.precision + scores.recall
    return 0.0 if total == 0 else 2 * scores.precision * scores.recall / total
