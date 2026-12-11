"""Compare two cross-encoder rerankers on SciFact (100 test queries).

First stage: in-app BM25 (bm25s) returns the top 30 documents per query.
Each reranker scores those 30 query-document pairs, so 3000 pairs per model.
Recall@30 of the first stage is the ceiling for any reranker on this setup.

Run with: uv run --group ml python spikes/reranker_bench.py
"""

import json
import time
from typing import cast

import bm25s
import numpy as np
import Stemmer
import torch
from beir_data import BeirSubset, load_subset, metrics_from_rankings, recall_at
from sentence_transformers import CrossEncoder

CANDIDATES = 30
MAX_LENGTH = 512
RERANKERS = (
    "BAAI/bge-reranker-v2-m3",
    "cross-encoder/ms-marco-MiniLM-L6-v2",
)


def first_stage(subset: BeirSubset) -> list[list[int]]:
    """Top CANDIDATES document indices per query from bm25s, best first."""
    stemmer = Stemmer.Stemmer("english")
    corpus_tokens = bm25s.tokenize(
        subset.doc_texts, stopwords="en", stemmer=stemmer, show_progress=False
    )
    retriever = bm25s.BM25()
    retriever.index(corpus_tokens, show_progress=False)
    query_tokens = bm25s.tokenize(
        subset.query_texts,
        stopwords="en",
        stemmer=stemmer,
        return_ids=False,
        show_progress=False,
    )
    rankings: list[list[int]] = []
    for single in cast(list[list[str]], query_tokens):
        result = retriever.retrieve(
            [single], k=CANDIDATES, show_progress=False, n_threads=0
        )
        rankings.append(result.documents[0].tolist())
    return rankings


def run_reranker(name: str, subset: BeirSubset, candidates: list[list[int]]) -> dict:
    torch.cuda.empty_cache()
    torch.cuda.reset_peak_memory_stats()
    model = CrossEncoder(
        name,
        device="cuda",
        max_length=MAX_LENGTH,
        model_kwargs={"torch_dtype": torch.float16},
    )

    pairs = [
        (query, subset.doc_texts[doc_index])
        for query, docs in zip(subset.query_texts, candidates, strict=True)
        for doc_index in docs
    ]
    start = time.perf_counter()
    raw = model.predict(pairs, batch_size=32, show_progress_bar=False)
    seconds = time.perf_counter() - start
    scores = np.asarray(raw, dtype=np.float32).reshape(len(candidates), CANDIDATES)

    rankings = [
        [docs[j] for j in np.argsort(-row)]
        for docs, row in zip(candidates, scores, strict=True)
    ]
    ndcg, recall = metrics_from_rankings(
        rankings, subset.doc_ids, subset.query_ids, subset.gold
    )
    peak_mib = torch.cuda.max_memory_allocated() / 2**20

    del model
    torch.cuda.empty_cache()
    return {
        "model": name,
        "nDCG@10": round(ndcg, 4),
        "Recall@10": round(recall, 4),
        "pairs": len(pairs),
        "ms_per_pair": round(1000 * seconds / len(pairs), 2),
        "peak_gpu_mib": round(peak_mib),
    }


def main() -> None:
    subset = load_subset("scifact")
    candidates = first_stage(subset)
    ndcg, recall = metrics_from_rankings(
        candidates, subset.doc_ids, subset.query_ids, subset.gold
    )
    stage_recall_30 = recall_at(
        candidates, subset.doc_ids, subset.query_ids, subset.gold, CANDIDATES
    )
    print(
        json.dumps(
            {
                "model": "bm25s first stage",
                "nDCG@10": round(ndcg, 4),
                "Recall@10": round(recall, 4),
                f"Recall@{CANDIDATES}": round(stage_recall_30, 4),
                "queries": len(subset.query_ids),
            }
        )
    )
    for name in RERANKERS:
        print(json.dumps(run_reranker(name, subset, candidates)))


if __name__ == "__main__":
    main()
