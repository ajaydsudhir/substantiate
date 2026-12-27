"""Visual late-interaction retrieval against text fusion, on ViDoRe V3 finance pages.

Question: does MaxSim over page-image patch vectors (ColModernVBERT) rank the gold
pages better than text retrieval over the page markdown, and does the two-stage
design (mean-pooled candidates, then exact MaxSim) lose quality against exact MaxSim?

Pool: the 2,942 finance pages only. The text baseline in docs/results/retrieval.md used
a 41,529-row pool across three corpora, so its numbers are not comparable. Here both
sides search the same pages, with the same 100 sampled questions (seed 1) and the same
page-level judgments, scored by evaluate_variant.

Encoder: ModernVBERT/colmodernvbert-merged (LoRA merged, MIT, about 250M
parameters), chosen because it fits the 6 GB GPU. Text dense uses the
project's embedder (Qwen3-Embedding-0.6B).

Usage (ml group needed; uses the GPU):

    uv run --group ml python -m substantiate.evaluation.visual_bench

The run writes data/runs/visual-finance.json (git-ignored). Nothing calls a paid API.
"""

import io
import json
import time
import uuid
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import numpy as np
import pyarrow.parquet as pq
from PIL import Image

from substantiate.domain.enums import Modality, SourceType
from substantiate.evaluation import vidore
from substantiate.evaluation.retrieval_bench import (
    CANDIDATES,
    DEV_SIZE,
    OUT_DIR,
    SEED,
    VIDORE_ROOT,
    VIDORE_SUBSET,
    evaluate_variant,
)
from substantiate.evaluation.runner import sample_questions
from substantiate.retrieval.dense import InMemoryDenseRetriever
from substantiate.retrieval.hybrid import HybridConfig, HybridRetriever
from substantiate.retrieval.keyword import Bm25Retriever, IndexedEvidence
from substantiate.retrieval.late_interaction import (
    LateInteractionRetriever,
    MaxSimReranker,
    PageVectors,
)

ENCODER = "ModernVBERT/colmodernvbert-merged"
NAMESPACE = uuid.UUID("6f1d2c3e-6a2b-4f0e-9c7d-2f5a1b8e4d10")
PRIMARY_K = 100
SENSITIVITY_K = 30
ENCODE_BATCH = 4
PATCH_CACHE = Path("data/raw/visual/colmodernvbert-merged-finance.npz")


def _page_id(doc: str, page: int) -> uuid.UUID:
    return uuid.uuid5(NAMESPACE, f"{doc}|{page}")


def load_pages(root: Path) -> list[dict[str, Any]]:
    """One row per page: key (doc|page, 1-based like the gold), markdown and image."""
    pages: list[dict[str, Any]] = []
    for path in sorted((root / "corpus").glob("*.parquet")):
        for row in pq.read_table(path).to_pylist():
            page = int(row["page_number_in_doc"]) + 1
            doc = str(row["doc_id"])
            pages.append(
                {
                    "id": _page_id(doc, page),
                    "key": f"{doc}|{page}",
                    "markdown": str(row["markdown"] or ""),
                    "image": row["image"]["bytes"],
                }
            )
    return pages


def encode_pages(model: Any, pages: Sequence[dict[str, Any]]) -> list[np.ndarray]:
    """Patch vectors per page as float16, unit-length rows."""
    vectors: list[np.ndarray] = []
    for start in range(0, len(pages), ENCODE_BATCH):
        batch = [
            Image.open(io.BytesIO(page["image"])).convert("RGB")
            for page in pages[start : start + ENCODE_BATCH]
        ]
        for tensor in model.encode_document(batch):
            array = tensor.detach().float().cpu().numpy()
            array /= np.linalg.norm(array, axis=1, keepdims=True)
            vectors.append(array.astype(np.float16))
    return vectors


def save_patches(path: Path, patches: Sequence[np.ndarray]) -> None:
    """All pages in one float16 array, with the row offset of each page."""
    path.parent.mkdir(parents=True, exist_ok=True)
    offsets = np.cumsum([0, *(len(p) for p in patches)])
    np.savez(path, vectors=np.concatenate(patches), offsets=offsets)


def load_patches(path: Path, pages: int) -> list[np.ndarray]:
    data = np.load(path)
    vectors, offsets = data["vectors"], data["offsets"]
    if len(offsets) - 1 != pages:
        raise ValueError(f"cache holds {len(offsets) - 1} pages, expected {pages}")
    return [vectors[offsets[i] : offsets[i + 1]] for i in range(pages)]


def encode_query_fn(model: Any):  # type: ignore[no-untyped-def]
    def encode(text: str) -> np.ndarray:
        array = model.encode_query([text])[0].detach().float().cpu().numpy()
        return array / np.linalg.norm(array, axis=1, keepdims=True)

    return encode


def judgments_for(
    questions: Sequence[Any], pool: set[str]
) -> dict[str, dict[str, int]]:
    """Page-level gold, as run_vidore builds it: gold locator page N is key page N+1."""
    gold: dict[str, dict[str, int]] = {}
    for question in questions:
        keys = {
            f"{item.source_id}|{int(item.locator.split()[1]) + 1}"
            for item in question.gold_evidence
            if item.locator and item.locator.startswith("page ")
        }
        keys &= pool
        if keys:
            gold[question.id] = {key: 1 for key in keys}
    return gold


def main() -> None:
    import torch
    from sentence_transformers import MultiVectorEncoder

    from substantiate.ingestion.embedding import SentenceTransformerEmbedder

    def progress(message: str) -> None:
        print(message, flush=True)

    pages = load_pages(VIDORE_ROOT)
    ids = {page["id"]: page["key"] for page in pages}
    pool = set(ids.values())
    questions = sample_questions(
        list(vidore.load(VIDORE_ROOT, subset=VIDORE_SUBSET)), DEV_SIZE, SEED
    )
    judgments = judgments_for(questions, pool)
    query_list = [(q.id, q.text) for q in questions if q.id in judgments]
    gold_pages = sum(len(keys) for keys in judgments.values())
    progress(f"pages {len(pages)}, queries {len(query_list)}, gold {gold_pages}")

    started = time.perf_counter()
    colvision = MultiVectorEncoder(
        ENCODER, device="cuda", model_kwargs={"torch_dtype": torch.float16}
    )
    if PATCH_CACHE.exists():
        patches = load_patches(PATCH_CACHE, len(pages))
        progress("visual patches loaded from cache")
    else:
        patches = encode_pages(colvision, pages)
        save_patches(PATCH_CACHE, patches)
    encode_seconds = time.perf_counter() - started
    progress(f"visual index ready: {encode_seconds:.0f} s")
    visual_pages = [
        PageVectors(evidence_id=page["id"], patches=vectors)
        for page, vectors in zip(pages, patches, strict=True)
    ]
    encode_query = encode_query_fn(colvision)

    text_embedder = SentenceTransformerEmbedder(device="cuda")
    markdowns = [page["markdown"] for page in pages]
    vectors = text_embedder.embed(markdowns)
    keyword = Bm25Retriever(
        [
            IndexedEvidence(
                evidence_id=page["id"],
                content=page["markdown"],
                source_type=SourceType.OFFICIAL_REPORT,
                published_on=None,
                modality=Modality.TEXT,
            )
            for page in pages
        ]
    )
    dense = InMemoryDenseRetriever(
        [
            (page["id"], page["markdown"], vec)
            for page, vec in zip(pages, vectors, strict=True)
        ],
        text_embedder,
    )
    fusion = HybridRetriever(
        config=HybridConfig(candidates=CANDIDATES, use_rerank=False),
        keyword=keyword,
        dense=dense,
    )
    variants = {
        "text keyword (BM25)": keyword,
        "text dense (Qwen3-0.6B)": dense,
        "text fusion (keyword + dense)": fusion,
        "visual mean-pool only": LateInteractionRetriever(
            visual_pages,
            encode_query=encode_query,
            candidates=len(visual_pages),
            rerank=False,
        ),
        f"visual two-stage K={SENSITIVITY_K}": LateInteractionRetriever(
            visual_pages, encode_query=encode_query, candidates=SENSITIVITY_K
        ),
        f"visual two-stage K={PRIMARY_K}": LateInteractionRetriever(
            visual_pages, encode_query=encode_query, candidates=PRIMARY_K
        ),
        "visual exact MaxSim (all pages)": LateInteractionRetriever(
            visual_pages, encode_query=encode_query
        ),
        f"text fusion -> visual MaxSim rerank (top {CANDIDATES})": HybridRetriever(
            config=HybridConfig(candidates=CANDIDATES, use_rerank=True),
            keyword=keyword,
            dense=dense,
            reranker=MaxSimReranker(
                {page.evidence_id: page.patches for page in visual_pages},
                encode_query=encode_query,
            ),
        ),
    }

    report: dict[str, Any] = {
        "setting": "vidore-v3:finance_en pages only",
        "pages": len(pages),
        "queries": len(query_list),
        "gold_pages": sum(len(v) for v in judgments.values()),
        "encoder": ENCODER,
        "visual_index_seconds": encode_seconds,
        "variants": {},
    }
    for name, retriever in variants.items():
        started = time.perf_counter()
        result = evaluate_variant(
            retriever,
            query_list,
            lambda hit: ids.get(hit.evidence_id, f"other|{hit.evidence_id}"),
            judgments,
            progress=progress,
            name=name,
        )
        result["ms_per_query"] = (
            1000 * (time.perf_counter() - started) / len(query_list)
        )
        report["variants"][name] = result
        ndcg, ms = result["ndcg@10"], result["ms_per_query"]
        progress(f"{name}: nDCG@10 {ndcg:.4f} ({ms:.1f} ms/query)")

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUT_DIR / "visual-finance.json").write_text(
        json.dumps(report, indent=2), encoding="utf-8"
    )
    torch.cuda.empty_cache()


if __name__ == "__main__":
    main()
