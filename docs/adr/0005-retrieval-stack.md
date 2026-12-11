# Use Qwen3-Embedding-0.6B, bge-reranker-v2-m3 and in-app BM25 as the retrieval stack

## Context and Problem Statement

Retrieval needs three choices: a dense embedder, a reranker over the candidates, and a keyword method for the sparse half of hybrid search. All three must run on the development laptop (RTX 4050, 6 GB VRAM), where the local generation tier (ADR 0004) shares the GPU. This decision covers the embedder, the reranker and the keyword method. It does not cover the PDF parser (ADR 0006) or the vision tier (ADR 0008).

## Considered Options

Embedder:

* `Qwen/Qwen3-Embedding-0.6B`
* `intfloat/multilingual-e5-large-instruct`
* `BAAI/bge-m3`

Reranker:

* `BAAI/bge-reranker-v2-m3`
* `cross-encoder/ms-marco-MiniLM-L6-v2`
* No reranker

Keyword method:

* bm25s, in the application process
* `pg_textsearch` BM25 extension, on a custom Postgres image
* `pg_search` BM25 extension (ParadeDB), on a custom Postgres image
* Postgres `ts_rank_cd`

## Decision Outcome

Chosen options: `Qwen/Qwen3-Embedding-0.6B` as the embedder, `BAAI/bge-reranker-v2-m3` as the reranker, and bm25s in the application process as the keyword method.

Evidence is from spike 28 (`spikes/README.md`, section 28), fp16, RTX 4050 6 GB. SciFact uses 100 test queries and the full corpus. SCIDOCS uses 100 queries and a 5464-document subset. Each model ran once.

**Embedder.** On SciFact, nDCG@10 was e5-large-instruct 0.7355, Qwen3-Embedding 0.7165, bge-m3 0.6571. Peak GPU was bge-m3 1479 MiB, Qwen3 1613 MiB, e5-large 2547 MiB. Qwen3 sits between the others on quality and uses about 0.9 GiB less GPU memory than e5-large. The margin over Qwen3 on SciFact (0.019 nDCG@10) is within the noise of 100 queries and one run. bge-m3 is behind on both quality measures and on SCIDOCS. Qwen3 is the default until a larger run settles the margin.

**Reranker.** On the bm25s top 30 for SciFact, nDCG@10 went from 0.7311 to 0.7930 with bge-reranker-v2-m3 (1444 MiB peak, 48.9 ms per pair). `ms-marco-MiniLM-L6-v2` reached 0.7189, below the first stage. It is also English-only, so it is rejected. The gain was measured on a weaker candidate set than the hybrid retriever will produce, so the choice is provisional.

**Keyword method.** On SciFact, bm25s reached nDCG@10 0.7311, `pg_textsearch` 0.7255 and `pg_search` 0.7339. The three BM25 methods differ by about 0.01, so quality does not separate them. bm25s is chosen because it needs no Postgres extension and no custom image. Its index is 4.0 MiB for SciFact and it is the fastest per query (0.08 ms). `pg_search` is rejected because it is AGPL-3.0, and the project does not accept that for a public demo. `pg_textsearch` is permissively licensed, but it needs a custom image for a gain that is not measurable here. Postgres `ts_rank_cd` is rejected: with an OR query it scored 0.3619 on SciFact. An AND query was not tested, so this rejects the OR form only.

### Drop conditions

* Embedder: replace Qwen3 with e5-large-instruct if a re-run on the full SciFact test split (about 300 queries) or a second BEIR dataset keeps e5-large ahead on nDCG@10 by at least 0.02.
* Reranker: re-measure on the phase 6 hybrid candidates. Drop it if the gain over the hybrid first stage is below 0.02 nDCG@10. This threshold matches the embedder rule.
* Keyword method: revisit only if the corpus outgrows in-app memory or keyword search must run inside Postgres with the vectors.

### Consequences

* Good, because all three components run on the 6 GB GPU, and the embedder and reranker together use about 3 GiB of peak GPU memory measured separately.
* Good, because bm25s needs no Postgres extension, so the database image stays the stock pgvector image from commit 15.
* Good, because every chosen component is under a permissive licence (see below).
* Bad, because bm25s keeps the keyword index in application memory. It does not scale to a corpus much larger than the benchmark subsets without a redesign.
* Bad, because the Qwen3 choice rests on one dataset pair, 100 queries and one run. The embedder ranking may change on other data.
* Bad, because the reranker costs about 49 ms per pair on this GPU. Its latency at top-k is not yet measured end to end.
* Bad, because the spike does not test the MRMR image-caption pairing that the plan mentions, so these numbers cover text retrieval only.

### Licences

* Qwen3-Embedding-0.6B: Apache-2.0
* bge-reranker-v2-m3: Apache-2.0
* bge-m3 and multilingual-e5-large-instruct: MIT
* bm25s 0.3.17: MIT (installed package metadata)
* Model licences were checked on the Hugging Face model pages (spike 28). Re-check before the demo release (phase 12).
