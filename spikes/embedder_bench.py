"""Compare three embedding models on a BEIR subset (100 test queries).

Measures nDCG@10, Recall@10, corpus encoding time and peak GPU memory.
Run with: uv run --group ml python spikes/embedder_bench.py --dataset scifact
"""

import argparse
import json
import time

import torch
from beir_data import (
    DISTRACTORS,
    BeirSubset,
    load_subset,
    metrics_from_rankings,
    top_k_indices,
)
from sentence_transformers import SentenceTransformer

MAX_SEQ_LEN = 512

E5_QUERY_PREFIX = (
    "Instruct: Given a scientific claim, retrieve documents that support "
    "or refute the claim\nQuery: "
)

# model id -> (prompt_name, prompt) used when encoding queries
MODELS: dict[str, tuple[str | None, str | None]] = {
    "Qwen/Qwen3-Embedding-0.6B": ("query", None),
    "BAAI/bge-m3": (None, None),
    "intfloat/multilingual-e5-large-instruct": (None, E5_QUERY_PREFIX),
}


def run_model(
    name: str,
    query_prompt: tuple[str | None, str | None],
    subset: BeirSubset,
) -> dict[str, float | str]:
    torch.cuda.empty_cache()
    torch.cuda.reset_peak_memory_stats()
    model = SentenceTransformer(
        name,
        device="cuda",
        model_kwargs={"torch_dtype": torch.float16},
    )
    model.max_seq_length = MAX_SEQ_LEN

    start = time.perf_counter()
    doc_vectors = model.encode(
        subset.doc_texts,
        batch_size=32,
        normalize_embeddings=True,
        convert_to_tensor=True,
    )
    corpus_seconds = time.perf_counter() - start

    query_vectors = model.encode(
        subset.query_texts,
        batch_size=32,
        normalize_embeddings=True,
        convert_to_tensor=True,
        prompt_name=query_prompt[0],
        prompt=query_prompt[1],
    )
    scores = (query_vectors @ doc_vectors.T).float().cpu().numpy()

    ndcg, recall = metrics_from_rankings(
        top_k_indices(scores), subset.doc_ids, subset.query_ids, subset.gold
    )
    peak_mib = torch.cuda.max_memory_allocated() / 2**20
    dim = int(doc_vectors.shape[1])

    del model, doc_vectors, query_vectors
    torch.cuda.empty_cache()
    return {
        "model": name,
        "nDCG@10": round(ndcg, 4),
        "Recall@10": round(recall, 4),
        "corpus_docs": len(subset.doc_ids),
        "corpus_encode_s": round(corpus_seconds, 1),
        "peak_gpu_mib": round(peak_mib),
        "dim": dim,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dataset", choices=sorted(DISTRACTORS), required=True)
    args = parser.parse_args()

    subset = load_subset(args.dataset, DISTRACTORS[args.dataset])
    print(
        f"dataset={args.dataset} corpus={len(subset.doc_ids)} "
        f"queries={len(subset.query_ids)}"
    )

    for name, query_prompt in MODELS.items():
        result = run_model(name, query_prompt, subset)
        result["dataset"] = args.dataset
        print(json.dumps(result))


if __name__ == "__main__":
    main()
