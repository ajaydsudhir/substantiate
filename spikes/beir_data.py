"""Shared BEIR loading and ranking metrics for the retrieval spikes.

A subset is the first N_QUERIES test queries that have relevant documents.
SCIDOCS is too large to encode for every model on the laptop, so its corpus is
the relevant documents for those queries plus a seeded sample of distractors.
"""

from dataclasses import dataclass

import numpy as np
from datasets import load_dataset

N_QUERIES = 100
TOP_K = 10
SEED = 0
DISTRACTORS = {"scifact": None, "scidocs": 5000}


@dataclass(frozen=True)
class BeirSubset:
    doc_ids: list[str]
    doc_texts: list[str]
    query_ids: list[str]
    query_texts: list[str]
    gold: dict[str, set[str]]


def load_subset(name: str, distractors: int | None = None) -> BeirSubset:
    """Load BeIR/<name>. Keep all documents if distractors is None."""
    corpus = load_dataset(f"BeIR/{name}", "corpus", split="corpus")
    queries = load_dataset(f"BeIR/{name}", "queries", split="queries")
    qrels = load_dataset(f"BeIR/{name}-qrels", split="test")

    relevant: dict[str, set[str]] = {}
    for row in qrels:
        if int(row["score"]) > 0:
            relevant.setdefault(str(row["query-id"]), set()).add(str(row["corpus-id"]))

    # (length, id) sorts SciFact integer ids as numbers; SCIDOCS hashes stay stable.
    query_rows = sorted(
        (row for row in queries if str(row["_id"]) in relevant),
        key=lambda row: (len(str(row["_id"])), str(row["_id"])),
    )[:N_QUERIES]
    query_ids = [str(row["_id"]) for row in query_rows]
    query_texts = [str(row["text"]) for row in query_rows]
    gold = {qid: relevant[qid] for qid in query_ids}

    docs = [
        (str(row["_id"]), f"{row['title']} {row['text']}".strip()) for row in corpus
    ]
    if distractors is not None:
        needed = set().union(*gold.values())
        others = [i for i, (doc_id, _) in enumerate(docs) if doc_id not in needed]
        rng = np.random.default_rng(SEED)
        sampled = set(
            rng.choice(
                others, size=min(distractors, len(others)), replace=False
            ).tolist()
        )
        docs = [
            pair for i, pair in enumerate(docs) if pair[0] in needed or i in sampled
        ]

    return BeirSubset(
        doc_ids=[doc_id for doc_id, _ in docs],
        doc_texts=[text for _, text in docs],
        query_ids=query_ids,
        query_texts=query_texts,
        gold=gold,
    )


def top_k_indices(scores: np.ndarray, k: int = TOP_K) -> list[list[int]]:
    """Indices of the k highest scores per row, best first."""
    return [np.argsort(-row)[:k].tolist() for row in scores]


def metrics_from_rankings(
    rankings: list[list[int]],
    doc_ids: list[str],
    query_ids: list[str],
    gold: dict[str, set[str]],
) -> tuple[float, float]:
    """Mean nDCG@10 and Recall@10. rankings[i] holds doc indices, best first."""
    ndcg_values, recall_values = [], []
    for ranked, qid in zip(rankings, query_ids, strict=True):
        relevant = gold[qid]
        gains = [1.0 if doc_ids[i] in relevant else 0.0 for i in ranked[:TOP_K]]
        dcg = sum(g / np.log2(rank + 2) for rank, g in enumerate(gains))
        ideal_hits = min(len(relevant), TOP_K)
        idcg = sum(1.0 / np.log2(rank + 2) for rank in range(ideal_hits))
        ndcg_values.append(dcg / idcg if idcg > 0 else 0.0)
        recall_values.append(sum(gains) / len(relevant))
    return float(np.mean(ndcg_values)), float(np.mean(recall_values))


def recall_at(
    rankings: list[list[int]],
    doc_ids: list[str],
    query_ids: list[str],
    gold: dict[str, set[str]],
    k: int,
) -> float:
    """Mean fraction of relevant documents found in the top k."""
    values = []
    for ranked, qid in zip(rankings, query_ids, strict=True):
        relevant = gold[qid]
        hits = sum(1 for i in ranked[:k] if doc_ids[i] in relevant)
        values.append(hits / len(relevant))
    return float(np.mean(values))
