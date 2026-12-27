# Visual late-interaction retrieval (plan step 245)

Method: retrieval only. No answer is generated and no paid API is called. Run with `uv run --group ml python -m substantiate.evaluation.visual_bench`; raw output is `data/runs/visual-finance.json`.

## Setup

- Pool: the 2,942 ViDoRe V3 finance_en pages only. The text baseline in [retrieval.md](retrieval.md) used a 41,529-row pool across three corpora, so its numbers are not comparable to this table.
- Questions: 100 dev questions (seed 1, same sampler as the text bench). 469 gold pages, page level. Gold keys match the text bench (469 of 469).
- Visual encoder: `ModernVBERT/colmodernvbert-merged` (MIT, LoRA merged, about 250M parameters), fp16 on an RTX 4050 Laptop GPU (6 GB). Each page gives about 1,150 patch vectors of 128 dims, stored as float16 (about 0.9 GB for the pool).
- Text dense: the project's embedder, Qwen3-Embedding-0.6B. Keyword: BM25 over the page markdown.
- Metric: nDCG@10 with a bootstrap 95% CI, computed by the same `evaluate_variant` as the text bench.
- Model load note: the encoder reports `custom_text_proj` as unexpected. That tensor is identical to the `1_Dense` layer, which the pipeline uses, so the warning is a duplicate and not a loading fault.

## Results

| Variant | nDCG@10 (95% CI) | Recall@10 | MRR | ms per query |
|---|---|---|---|---|
| text keyword (BM25) | 0.149 (0.104 to 0.198) | 0.199 | 0.186 | 37 |
| text dense (Qwen3-0.6B) | **0.385** (0.323 to 0.447) | 0.439 | 0.511 | 78 |
| text fusion (keyword + dense) | 0.348 (0.293 to 0.406) | 0.401 | 0.471 | 83 |
| text fusion, then visual MaxSim rerank (top 30) | 0.327 (0.271 to 0.386) | 0.427 | 0.404 | 165 |
| visual mean-pool only (all pages) | 0.013 (0.001 to 0.032) | 0.022 | 0.010 | 17 |
| visual two-stage, K=30 | 0.035 (0.009 to 0.069) | 0.038 | 0.046 | 104 |
| visual two-stage, K=100 | 0.070 (0.036 to 0.109) | 0.071 | 0.118 | 213 |
| visual exact MaxSim (all pages) | 0.281 (0.218 to 0.341) | 0.348 | 0.356 | 3,248 |

Visual index build: 2,804 s (one-off). The patch vectors are cached in `data/raw/visual/` (git-ignored). Latency is from one laptop GPU run. Timings vary with what else is running, so compare them only roughly.

## Findings

1. The planned first stage fails. Ranking pages by the cosine of their mean-pooled patch vector gives nDCG@10 0.013. Keeping the top 100 pooled candidates and then running exact MaxSim gives 0.070, far below exact MaxSim over all pages (0.281). The loss is in candidate recall, not in MaxSim.
2. Exact MaxSim works but does not beat text. It scores 0.281 against 0.385 for text dense. The CIs do not overlap at the top, so on this pool text dense is better.
3. Visual MaxSim does not help as a reranker either. Reranking the top 30 of text fusion with MaxSim gives 0.327, below text fusion alone (0.348). Recall@10 rises from 0.401 to 0.427, but the order of the top ranks gets worse.
4. Exact MaxSim is too slow for the planned setting. About 3 s per query in a numpy loop over 2,942 pages.

## Limits

- One encoder, one pool, 100 queries. The CIs are wide, about ±0.05 to ±0.06 on nDCG@10.
- Latency comes from a single laptop run in numpy. It does not measure pgvector and is not a production figure.
- The pgvector HNSW candidate search was not built or measured. The candidate stage tested here is exact cosine over pooled vectors, which is what HNSW approximates.
- Page-level relevance. A relevant region on a page scores the same as the whole page.
- A different pooling (rows or columns, as in Qdrant's tutorial) or a per-token candidate search could change finding 1. Not tested.

## Decision status

The plan's option 1 (pooled pgvector candidates, then MaxSim) is not supported by this measurement. The modified option 1 (MaxSim as a reranker over text fusion) is not supported either: it lowers nDCG@10. Text fusion stays the ranking path. Visual retrieval is not wired into the pipeline. Visual evidence (page images) can still be shown with an answer, as a display-only use; that is a separate design decision and is not measured here.
