"""Retrieval bench for phase 6: B1, B2 and their component ablations.

Only retrieval is measured. No model answers a question here, so the run costs
no API money. The keyword stage, dense stage, rank fusion and cross-encoder are
the same code the B1 and B2 variants use.

Two settings:
- vidore: ViDoRe V3 finance dev questions against the knowledge base in Postgres
  (every ingested document). Relevance is page level. A hit counts when its
  (document, page) is gold. Later hits on a page already ranked count as misses,
  so they still take a rank.
- beir: SciFact (all documents) or SCIDOCS (gold plus 5,000 seeded distractors),
  in memory, document-level relevance. This is the subset of spike 28.

The ViDoRe gold locator gives the 0-based page from the parquet. Ingestion stores
pages 1-based, so the bench adds 1 to the gold page before matching. A coverage
figure in the output shows how many gold pages the knowledge base holds.

Usage (the ml group is needed for the embedder and the cross-encoder):

    uv run --group ml python -m substantiate.evaluation.retrieval_bench vidore
    uv run --group ml python -m substantiate.evaluation.retrieval_bench beir scifact
    uv run --group ml python -m substantiate.evaluation.retrieval_bench beir scidocs
"""

import argparse
import importlib
import json
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from uuid import UUID

import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session

from substantiate.domain.enums import Modality, SourceType
from substantiate.evaluation import vidore
from substantiate.evaluation.bootstrap import (
    bootstrap_mean_ci,
    paired_bootstrap_difference,
)
from substantiate.evaluation.retrieval_metrics import (
    Judgments,
    Scores,
    per_query_scores,
)
from substantiate.evaluation.runner import sample_questions
from substantiate.ingestion.vidore_corpus import read_documents, source_for
from substantiate.retrieval.dense import DenseRetriever, InMemoryDenseRetriever
from substantiate.retrieval.filters import Filters
from substantiate.retrieval.hybrid import HybridConfig, HybridRetriever
from substantiate.retrieval.interfaces import Hit, Reranker, Retriever
from substantiate.retrieval.keyword import Bm25Retriever, IndexedEvidence
from substantiate.retrieval.rerank import CrossEncoderScorer, ScoringReranker
from substantiate.settings import Settings
from substantiate.storage.engine import make_engine
from substantiate.storage.orm import EvidenceRow, SourceRow

DEV_SIZE = 100
SEED = 1
BEIR_QUERIES = 100
BEIR_SEED = 0
SCIDOCS_DISTRACTORS = 5000
CANDIDATES = 30  # as in spike 28
K = 10
VIDORE_ROOT = Path("data/raw/vidore-finance")
VIDORE_SUBSET = "finance_en"
NO_FILTER = Filters()
OUT_DIR = Path("data/runs")


@dataclass(frozen=True)
class Relevance:
    """Judgments for ranx, plus how each query's keys were built."""

    judgments: Judgments
    skipped_queries: int


def variants(
    keyword: Retriever, dense: Retriever, reranker: Reranker
) -> dict[str, Retriever]:
    """B1, the single stages, B2 and one variant per switched-off component."""

    def hybrid(**switches: bool) -> HybridRetriever:
        return HybridRetriever(
            config=HybridConfig(candidates=CANDIDATES, **switches),
            keyword=keyword,
            dense=dense,
            reranker=reranker,
        )

    return {
        "B1 dense only": dense,
        "keyword only": keyword,
        "B2 full": hybrid(),
        "B2 without keyword": hybrid(use_keyword=False),
        "B2 without dense": hybrid(use_dense=False),
        "B2 without fusion": hybrid(use_fusion=False),
        "B2 without reranker": hybrid(use_rerank=False),
    }


def ranked_run(
    hits: Sequence[Hit], key_of: Callable[[Hit], str], first_seen: set[str]
) -> dict[str, float]:
    """Run scores for one query: rank order becomes score, first copy of a key wins.

    Every hit keeps its rank. A hit whose key was already ranked gets its own
    unique key, so it takes a position and is not relevant.
    """
    run: dict[str, float] = {}
    total = len(hits)
    for position, hit in enumerate(hits):
        key = key_of(hit)
        if key in first_seen:
            key = f"dup|{hit.evidence_id}"
        first_seen.add(key)
        run[key] = float(total - position)
    return run


def evaluate_variant(
    retriever: Retriever,
    questions: Sequence[tuple[str, str]],
    key_of: Callable[[Hit], str],
    judgments: Judgments,
    *,
    progress: Callable[[str], None],
    name: str,
) -> dict[str, Any]:
    run: Scores = {}
    for index, (qid, text) in enumerate(questions, start=1):
        hits = retriever.retrieve(text, NO_FILTER, K)
        run[qid] = ranked_run(hits, key_of, set())
        if index % 25 == 0:
            progress(f"{name}: {index}/{len(questions)} queries")
    ndcg = per_query_scores(judgments, run, f"ndcg@{K}")
    recall = per_query_scores(judgments, run, f"recall@{K}")
    mrr = per_query_scores(judgments, run, "mrr")
    order = [qid for qid, _ in questions]
    ndcg_values = [ndcg[qid] for qid in order]
    interval = bootstrap_mean_ci(ndcg_values, seed=SEED)
    return {
        "ndcg@10": interval.mean,
        "ndcg@10_ci": [interval.low, interval.high],
        "recall@10": float(np.mean([recall[qid] for qid in order])),
        "mrr": float(np.mean([mrr[qid] for qid in order])),
        "per_query_ndcg": ndcg_values,
    }


def summarise(results: dict[str, dict[str, Any]], order: Sequence[str]) -> list[str]:
    lines = [
        "| Variant | nDCG@10 (95% CI) | Recall@10 | MRR |",
        "|---|---|---|---|",
    ]
    for name in order:
        row = results[name]
        low, high = row["ndcg@10_ci"]
        lines.append(
            f"| {name} | {row['ndcg@10']:.4f} ({low:.4f} to {high:.4f}) | "
            f"{row['recall@10']:.4f} | {row['mrr']:.4f} |"
        )
    return lines


class CachedScorer:
    """Caches cross-encoder scores by (query, passage), shared by the ablations."""

    def __init__(self, scorer: CrossEncoderScorer) -> None:
        self._scorer = scorer
        self._cache: dict[tuple[str, str], float] = {}

    def score(self, pairs: Sequence[tuple[str, str]]) -> list[float]:
        missing = [pair for pair in dict.fromkeys(pairs) if pair not in self._cache]
        if missing:
            for pair, value in zip(missing, self._scorer.score(missing), strict=True):
                self._cache[pair] = value
        return [self._cache[pair] for pair in pairs]


def reranker_gain(results: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """Paired nDCG@10 gain of the cross-encoder over the hybrid stage (ADR 0005)."""
    gain = paired_bootstrap_difference(
        results["B2 full"]["per_query_ndcg"],
        results["B2 without reranker"]["per_query_ndcg"],
        seed=SEED,
    )
    return {
        "mean": gain.mean,
        "ci": [gain.low, gain.high],
        "drop_threshold": 0.02,
        "below_threshold": gain.mean < 0.02,
    }


def run_vidore(
    session: Session, embedder: Any, progress: Callable[[str], None]
) -> dict:
    questions = sample_questions(
        list(vidore.load(VIDORE_ROOT, subset=VIDORE_SUBSET)), DEV_SIZE, SEED
    )
    infos = read_documents(VIDORE_ROOT / "documents_metadata")
    doc_for_origin = {source_for(info).origin: doc_id for doc_id, info in infos.items()}

    rows = session.execute(
        select(
            EvidenceRow.id,
            EvidenceRow.content,
            EvidenceRow.modality,
            EvidenceRow.location,
            SourceRow.origin,
            SourceRow.source_type,
            SourceRow.published_on,
        ).join(SourceRow, SourceRow.id == EvidenceRow.source_id)
    ).all()
    kb = [
        IndexedEvidence(
            evidence_id=row.id,
            content=row.content,
            source_type=SourceType(row.source_type),
            published_on=row.published_on,
            modality=Modality(row.modality),
        )
        for row in rows
    ]
    place: dict[UUID, str] = {}
    for row in rows:
        doc = doc_for_origin.get(row.origin)
        page = (row.location or {}).get("page")
        if doc is not None and page is not None:
            place[row.id] = f"{doc}|{page}"
    kb_places = set(place.values())

    gold: Judgments = {}
    gold_total = gold_found = 0
    for question in questions:
        keys = {
            f"{item.source_id}|{int(item.locator.split()[1]) + 1}"
            for item in question.gold_evidence
            if item.locator and item.locator.startswith("page ")
        }
        if keys:
            gold[question.id] = {key: 1 for key in keys}
            gold_total += len(keys)
            gold_found += len(keys & kb_places)
    skipped = len(questions) - len(gold)

    def key_of(hit: Hit) -> str:
        return place.get(hit.evidence_id, f"other|{hit.evidence_id}")

    keyword = Bm25Retriever(kb)
    dense = DenseRetriever(session, embedder)
    reranker = ScoringReranker(CachedScorer(CrossEncoderScorer()))
    query_list = [(q.id, q.text) for q in questions if q.id in gold]

    results: dict[str, dict[str, Any]] = {}
    for name, retriever in variants(keyword, dense, reranker).items():
        results[name] = evaluate_variant(
            retriever, query_list, key_of, gold, progress=progress, name=name
        )
    return {
        "setting": "vidore-v3:finance_en",
        "queries": len(query_list),
        "skipped_without_page_gold": skipped,
        "knowledge_base_rows": len(kb),
        "gold_pages": gold_total,
        "gold_pages_in_knowledge_base": gold_found,
        "variants": results,
        "reranker_gain": reranker_gain(results),
    }


def _beir_subset(
    name: str,
) -> tuple[list[str], list[str], list[str], list[str], dict[str, set[str]]]:
    # Imported here: `datasets` is in the ml group, which CI and default syncs skip.
    # importlib keeps ty from resolving it, so the check is the same with or without ml.
    load_dataset = importlib.import_module("datasets").load_dataset

    corpus = load_dataset(f"BeIR/{name}", "corpus", split="corpus")
    queries = load_dataset(f"BeIR/{name}", "queries", split="queries")
    qrels = load_dataset(f"BeIR/{name}-qrels", split="test")
    relevant: dict[str, set[str]] = {}
    for row in qrels:
        if int(row["score"]) > 0:
            relevant.setdefault(str(row["query-id"]), set()).add(str(row["corpus-id"]))
    query_rows = sorted(
        (row for row in queries if str(row["_id"]) in relevant),
        key=lambda row: (len(str(row["_id"])), str(row["_id"])),
    )[:BEIR_QUERIES]
    query_ids = [str(row["_id"]) for row in query_rows]
    query_texts = [str(row["text"]) for row in query_rows]
    gold = {qid: relevant[qid] for qid in query_ids}
    docs = [
        (str(row["_id"]), f"{row['title']} {row['text']}".strip()) for row in corpus
    ]
    if name == "scidocs":
        needed = set().union(*gold.values())
        others = [i for i, (doc_id, _) in enumerate(docs) if doc_id not in needed]
        rng = np.random.default_rng(BEIR_SEED)
        sampled = set(
            rng.choice(
                others, size=min(SCIDOCS_DISTRACTORS, len(others)), replace=False
            ).tolist()
        )
        docs = [
            pair for i, pair in enumerate(docs) if pair[0] in needed or i in sampled
        ]
    doc_ids = [doc_id for doc_id, _ in docs]
    doc_texts = [text for _, text in docs]
    return doc_ids, doc_texts, query_ids, query_texts, gold


def run_beir(name: str, embedder: Any, progress: Callable[[str], None]) -> dict:
    doc_ids, doc_texts, query_ids, query_texts, gold = _beir_subset(name)
    progress(f"{name}: {len(doc_ids)} documents, {len(query_ids)} queries; embedding")
    vectors = embedder.embed(doc_texts)
    ids = [UUID(int=index + 1) for index in range(len(doc_ids))]
    doc_of = dict(zip(ids, doc_ids, strict=True))
    text_of = dict(zip(ids, doc_texts, strict=True))
    kb = [
        IndexedEvidence(
            evidence_id=uid,
            content=text_of[uid],
            source_type=SourceType.OTHER,
            published_on=None,
            modality=Modality.TEXT,
        )
        for uid in ids
    ]
    keyword = Bm25Retriever(kb)
    dense = InMemoryDenseRetriever(
        [(uid, text_of[uid], vector) for uid, vector in zip(ids, vectors, strict=True)],
        embedder,
    )
    reranker = ScoringReranker(CachedScorer(CrossEncoderScorer()))
    judgments: Judgments = {qid: {doc: 1 for doc in docs} for qid, docs in gold.items()}
    query_list = list(zip(query_ids, query_texts, strict=True))

    def key_of(hit: Hit) -> str:
        return doc_of[hit.evidence_id]

    results: dict[str, dict[str, Any]] = {}
    for variant_name, retriever in variants(keyword, dense, reranker).items():
        results[variant_name] = evaluate_variant(
            retriever,
            [(qid, text) for qid, text in query_list],
            key_of,
            judgments,
            progress=progress,
            name=variant_name,
        )
    return {
        "setting": f"beir:{name}",
        "queries": len(query_list),
        "documents": len(doc_ids),
        "variants": results,
        "reranker_gain": reranker_gain(results),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = parser.add_subparsers(dest="setting", required=True)
    sub.add_parser("vidore")
    beir = sub.add_parser("beir")
    beir.add_argument("dataset", choices=["scifact", "scidocs"])
    args = parser.parse_args()

    from substantiate.ingestion.embedding import SentenceTransformerEmbedder

    def progress(message: str) -> None:
        print(message, flush=True)

    embedder = SentenceTransformerEmbedder()
    if args.setting == "vidore":
        engine = make_engine(Settings().database_url)
        with Session(engine) as session:
            report = run_vidore(session, embedder, progress)
        engine.dispose()
        stem = "vidore-finance"
    else:
        report = run_beir(args.dataset, embedder, progress)
        stem = args.dataset
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    out = OUT_DIR / f"retrieval-{stem}.json"
    out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    order = list(report["variants"])
    for line in summarise(report["variants"], order):
        print(line)
    print(json.dumps(report["reranker_gain"]))
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
