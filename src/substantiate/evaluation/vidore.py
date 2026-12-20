"""ViDoRe V3 adapter: queries, qrels and corpus from the Hugging Face parquet export.

Expected layout under `root` (as `substantiate.evaluation.download` writes it):
    root/queries/*.parquet   query_id, query, answer
    root/qrels/*.parquet     query_id, corpus_id, score, bounding_boxes
    root/corpus/*.parquet    corpus_id, doc_id, page_number_in_doc
                             (image and markdown columns are not read)

Bounding boxes arrive as x1/x2/y1/y2 dicts and become (x0, y0, x1, y1). Only
qrels with score > 0 are gold. Answers are the dataset's reference answers.
"""

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pyarrow.parquet as pq

from substantiate.evaluation.dataset import GoldEvidence, Question

DATASET = "vidore-v3"


def _read(root: Path, folder: str, columns: list[str]) -> list[dict[str, Any]]:
    files = sorted((root / folder).glob("*.parquet"))
    if not files:
        raise FileNotFoundError(f"no parquet files in {root / folder}")
    rows: list[dict[str, Any]] = []
    for file in files:
        rows.extend(pq.read_table(file, columns=columns).to_pylist())
    return rows


def _gold_by_query(
    root: Path, pages: dict[int, dict[str, Any]]
) -> dict[int, list[GoldEvidence]]:
    gold: dict[int, list[GoldEvidence]] = {}
    for row in _read(
        root, "qrels", ["query_id", "corpus_id", "score", "bounding_boxes"]
    ):
        if int(row["score"]) <= 0:
            continue
        page = pages[int(row["corpus_id"])]
        source_id = str(page["doc_id"])
        locator = f"page {page['page_number_in_doc']}"
        evidence = gold.setdefault(int(row["query_id"]), [])
        boxes = row["bounding_boxes"] or []
        if not boxes:
            evidence.append(GoldEvidence(source_id=source_id, locator=locator))
        for box in boxes:
            bbox = (
                float(box["x1"]),
                float(box["y1"]),
                float(box["x2"]),
                float(box["y2"]),
            )
            evidence.append(
                GoldEvidence(source_id=source_id, locator=locator, bbox=bbox)
            )
    return gold


def load(root: Path, *, subset: str) -> Iterator[Question]:
    """Yield one Question per query. `subset` names the dataset, e.g. finance_en."""
    pages = {
        int(row["corpus_id"]): row
        for row in _read(root, "corpus", ["corpus_id", "doc_id", "page_number_in_doc"])
    }
    gold = _gold_by_query(root, pages)
    queries = _read(root, "queries", ["query_id", "query", "answer"])
    for row in sorted(queries, key=lambda r: int(r["query_id"])):
        query_id = int(row["query_id"])
        yield Question(
            id=str(query_id),
            dataset=f"{DATASET}:{subset}",
            text=str(row["query"]),
            gold_evidence=tuple(gold.get(query_id, ())),
            gold_answer=str(row["answer"]),
        )
