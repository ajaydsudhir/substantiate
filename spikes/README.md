# Spikes

Spikes are short experiments that answer one technical question each. Each one ends with a recorded result, including negative results. Decisions drawn from them go in `docs/adr/`.

Spike code is type-checked and linted like the rest of the repository. Its heavy packages live in the `ml` dependency group, which CI does not install. Run spike scripts with `--group ml`:

```bash
uv run --group ml python spikes/<script>.py
```

## 21. PyTorch with CUDA on the RTX 4050

Script: `cuda_check.py`

Command:

```bash
uv run --group ml python spikes/cuda_check.py
```

Output (2026-12-08):

```text
torch version: 2.15.0+cu132
built with CUDA: 13.2
cuda available: True
device 0: NVIDIA GeForce RTX 4050 Laptop GPU
device 0 memory: 5.6 GiB
```

Notes:

- The PyPI wheel for Linux already bundles CUDA 13.2, so no custom PyTorch index is needed. The driver (595.112.07) reports a maximum of CUDA 13.2, so the wheel and driver match exactly.
- The GPU has 6141 MiB in `nvidia-smi`. PyTorch reports 5.6 GiB usable.
- Torch prints `Failed to initialize NumPy` on import. It is a warning only. numpy is not a dependency of this project, so the warning stays.
- Without `--group ml`, `import torch` fails in a fresh environment, and `uv sync` (which CI uses) removes torch from an existing one.

## 23. LiteLLM calls to Anthropic and OpenAI

Script: `llm_providers.py`

Command (makes paid calls for each provider whose key is set):

```bash
uv run python spikes/llm_providers.py
```

Status: code complete. The live run is not done yet. It makes paid calls, so it waits until the owner needs the result. Record the output here when it runs, with the date.

Notes:

- LiteLLM 1.112.3 loads `.env` on import when `LITELLM_MODE` is unset or `DEV` (`litellm/_process_defaults.py`). The script needs no extra step to read keys.
- `claude-haiku-5-5` and `gpt-6-luna` are in LiteLLM's local cost map, both marked `supports_response_schema: True`. The script uses the provider-prefixed names (`anthropic/...`, `openai/...`). An offline run with a fake response returned a cost for both names from the local price table. The live run still has to confirm the cost for the provider's real response.
- Offline check (no API call): a fake `litellm.completion` covered valid output, malformed output, a provider error, and missing keys. The provider paths behaved as the script's output describes.
- No sampling parameters are sent, so each provider's default applies.

## 24. LiteLLM fallback and budget behaviour

Script: `litellm_fallback_budget.py`

Command (offline: every deployment answers with `mock_response`, so no provider is called, no key is used and nothing is charged):

```bash
uv run python spikes/litellm_fallback_budget.py
```

Output (run offline on 2026-12-10, LiteLLM 1.112.3):

```text
== router: primary succeeds
answer: 'answer from primary'

== router: primary rate-limited, fallback set
answer: 'answer from backup'

== router: primary rate-limited, no fallback
raised: RateLimitError

== router: primary context too long, fallback set
answer: 'answer from backup'

== budget: litellm.max_budget
counter over the limit: blocked before the call (Budget has been exceeded! Current cost: 0.02, Max budget: 0.01)
counter under the limit: answer 'answer under budget'
counter after one mocked call: 0.0
```

Findings:

- **Router fallback works for the errors tested.** `fallbacks` moved a rate-limit error and a context-length error to the backup deployment. With no fallback configured, the error reached the caller. The Router retries twice by default; the spike sets `num_retries=0` so that retries do not hide a failure. Production code must set the retry count on purpose.
- **The global budget is a process-wide counter, not a per-investigation cap.** `litellm.max_budget` is compared with one shared counter (`litellm._current_cost`) before each call. A call that starts under the cap runs even if its own cost takes the total over it. A later call is then refused. From the source, the check is reactive, so one call can overshoot the cap. The overshoot was not tested live.
- **The mocked call did not move the counter.** Whether real calls add their cost to it was not tested offline. It needs a live call, which this project does not run during setup.
- **Consequence for the design.** LiteLLM's counter cannot be the investigation budget. The project's own budget (commit 63) must check the estimated cost before each call and record the actual cost from `completion_cost` afterwards. LiteLLM's counter can stay as a process-wide backstop.
- **`BudgetManager` is not a fit.** In `local` mode it reads and writes `user_cost.json` in the working directory. In `hosted` mode it stores data with a remote service. Neither suits a per-investigation cap.
- **Proxy budgets do not apply to the SDK.** The key, team and per-model budgets in LiteLLM's documentation belong to the proxy server, which this project does not use.

## 26. vLLM on the RTX 4050

Script: `vllm_bench.py` (standard library only). The server runs in the `vllm/vllm-openai` container.

Prerequisite: the NVIDIA Container Toolkit. On 2026-12-10 `docker info` listed only the `runc` runtime, so `docker run --gpus all` could not work. The toolkit was installed from the NVIDIA install guide and checked with `sudo docker run --rm --runtime=nvidia --gpus all ubuntu nvidia-smi`, which showed the RTX 4050.

Server command (model: `Qwen/Qwen3-4B-AWQ`, Apache-2.0, AWQ 4-bit, native context 32,768; the model page gives no VRAM figure):

```bash
docker run -d --name vllm-qwen3-4b --runtime nvidia --gpus all \
    -v ~/.cache/huggingface:/root/.cache/huggingface \
    -p 8000:8000 --ipc=host \
    vllm/vllm-openai:latest \
    --model Qwen/Qwen3-4B-AWQ --quantization awq \
    --max-model-len 2048 --gpu-memory-utilization 0.80
```

Bench, once `/health` answers:

```bash
uv run python spikes/vllm_bench.py
```

Results (2026-12-10, image `vllm/vllm-openai@sha256:626d4b152473e627bf5e90e91e4e37a654e9e3701c27926e89acec55a6cc3c56`, vLLM v0.35.0 as logged):

| Measure | Value |
|---|---|
| Context length served | 2048 tokens (4096 failed, see below) |
| GPU memory in use, whole GPU, after load and after runs | 3965 MiB of 6141 MiB |
| Weights in memory | 2.5 GiB |
| KV cache available at 0.80 utilisation | 1.01 GiB |
| Generation, 5 greedy runs, 252 tokens each | 61.2, 61.8, 61.7, 61.6, 61.4 tokens/s |
| Time per run, including prompt processing | about 4.1 s |
| Model load, first start (weights downloaded during it) | 750.9 s |
| Model load, second start (cache warm) | 5.4 s |

Negative result: with `--max-model-len 4096` the engine stopped during startup with `ValueError: To serve at least one request with the model's max seq len (4096), (0.56 GiB KV cache is needed, which is larger than the available KV cache memory (0.34 GiB))`. The log estimated 2496 tokens as the largest context that fits at 0.80 utilisation. The spike therefore uses 2048.

Notes:

- Measured on one request at a time. The numbers are not a throughput test under concurrent load.
- The timing includes prompt processing. The first run after load was no slower than the others.
- Qwen3 answers with its reasoning in the reply, since no reasoning parser is set. Each reply was 252 tokens, below the 256 cap, and this count includes that text.
- `nvidia-smi` reports the whole GPU, so the 3965 MiB figure includes the desktop's own use. The idle baseline was about 11 MiB.
- This fits within the 6 GB limit at 2048 tokens. Whether a 4B local tier is worth its cost is decided in ADR 0004 (commit 27).

## 28. Retrieval stack on 6 GB

Scripts: `beir_data.py` (shared loader and metrics), `embedder_bench.py`, `keyword_bench.py`, `reranker_bench.py`, and the image in `postgres-textsearch/Dockerfile`.

Commands:

```bash
uv run --group ml python spikes/embedder_bench.py --dataset scifact
uv run --group ml python spikes/embedder_bench.py --dataset scidocs
uv run --group ml python spikes/keyword_bench.py --dataset scifact --method bm25s
uv run --group ml python spikes/keyword_bench.py --dataset scifact --method pg_textsearch --dsn postgresql://postgres:spike@127.0.0.1:55433/postgres
uv run --group ml python spikes/keyword_bench.py --dataset scifact --method pg_search --dsn postgresql://postgres:spike@127.0.0.1:55432/postgres
uv run --group ml python spikes/reranker_bench.py
```

Setup, 2026-12-10 and 2026-12-11, RTX 4050 6 GB, fp16:

- Subsets: the first 100 test queries with relevant documents. SciFact uses its full corpus (5183 documents). SCIDOCS is too large to encode three models, so its corpus is the 464 relevant documents for those queries plus 5000 seeded distractors (5464 documents). SCIDOCS numbers are therefore higher than full-corpus numbers would be.
- Each model is run once. With 100 queries, differences below about 0.02 nDCG@10 are likely noise.

### Dense embedders

| Dataset | Model | nDCG@10 | Recall@10 | Corpus encode (s) | Peak GPU (MiB) | Dim |
|---|---|---|---|---|---|---|
| SciFact | `Qwen/Qwen3-Embedding-0.6B` | 0.7165 | 0.8267 | 351.6 | 1613 | 1024 |
| SciFact | `BAAI/bge-m3` | 0.6571 | 0.7927 | 219.2 | 1479 | 1024 |
| SciFact | `intfloat/multilingual-e5-large-instruct` | 0.7355 | 0.8650 | 223.2 | 2547 | 1024 |
| SCIDOCS | `Qwen/Qwen3-Embedding-0.6B` | 0.3663 | 0.3685 | 381.5 | 1610 | 1024 |
| SCIDOCS | `BAAI/bge-m3` | 0.2590 | 0.2640 | 185.1 | 1476 | 1024 |
| SCIDOCS | `intfloat/multilingual-e5-large-instruct` | 0.3166 | 0.3220 | 186.5 | 2545 | 1024 |

The SciFact rows for these models match the first run (before the shared loader), except corpus encode time, which varies between runs.

### Keyword search

| Dataset | Method | nDCG@10 | Recall@10 | Recall@100 | Index build (s) | Index (MiB) | ms per query |
|---|---|---|---|---|---|---|---|
| SciFact | bm25s, in-app, stemmed | 0.7311 | 0.8478 | 0.9450 | 0.49 | 4.0 | 0.08 |
| SciFact | `pg_textsearch` BM25 | 0.7255 | 0.8503 | 0.9517 | 0.91 | 3.65 | 0.40 |
| SciFact | `pg_search` BM25 (ParadeDB) | 0.7339 | 0.8553 | 0.9530 | 0.36 | 5.5 | 1.35 |
| SciFact | `ts_rank_cd`, OR query | 0.3619 | 0.5883 | 0.8143 | 1.06 | 4.38 | 444.55 |
| SCIDOCS | bm25s, in-app, stemmed | 0.2669 | 0.2725 | 0.4865 | 0.43 | 3.54 | 0.10 |
| SCIDOCS | `pg_textsearch` BM25 | 0.2731 | 0.2765 | 0.4885 | 0.76 | 3.01 | 0.38 |
| SCIDOCS | `pg_search` BM25 (ParadeDB) | 0.2625 | 0.2640 | 0.4845 | 0.31 | 5.28 | 0.92 |
| SCIDOCS | `ts_rank_cd`, OR query | 0.0921 | 0.1165 | 0.3535 | 0.86 | 3.53 | 337.51 |

Notes:

- `ts_rank_cd` was run with an OR of the query's words. Cover-density ranking favours long documents that repeat common words, so it scores far below BM25 on this query form. An AND variant (`plainto_tsquery`) was not tested, so this is not a verdict on `ts_rank_cd` in general.
- The three BM25 methods are within about 0.01 nDCG@10 of each other on both datasets. Speed and index size separate them, not quality.
- Index size is the memory measure for keyword search. For bm25s it is the sum of the NumPy arrays of the index.

### Rerankers

First stage is bm25s top 30 per query, on SciFact, 100 queries, so each reranker scores 3000 pairs. Recall@30 of the first stage is 0.9097, the ceiling for any reranker here.

| Model | nDCG@10 | Recall@10 | ms per pair | Peak GPU (MiB) |
|---|---|---|---|---|
| First stage, bm25s (no reranker) | 0.7311 | 0.8478 | — | — |
| `BAAI/bge-reranker-v2-m3` | 0.7930 | 0.8777 | 48.88 | 1444 |
| `cross-encoder/ms-marco-MiniLM-L6-v2` | 0.7189 | 0.8247 | 2.83 | 1270 |

`ms-marco-MiniLM` is trained on MS MARCO and is English-only. It is a cheap reference, not a candidate for the multilingual setting.

### Postgres images

Both extensions install in one Postgres image.

- **pg_textsearch on pgvector.** `postgresql-18-pg-textsearch` 1.6.1 from the PGDG apt repository, added to `pgvector/pgvector:0.8.7-pg18-trixie`, with `shared_preload_libraries=pg_textsearch`. `CREATE EXTENSION vector` and `pg_textsearch` both work. Licence: PostgreSQL (permissive).
- **pg_search on ParadeDB.** `paradedb/paradedb:latest-pg18` contains `pg_search` 0.28.0 and `vector` 0.8.7. Licence: AGPL-3.0-or-later (`/usr/share/doc/postgresql-18-pg-search/copyright`). Using it as a service without modification is not the same as shipping modified AGPL code, but it needs an ADR decision before use.
- The two BM25 access methods are both named `bm25`, so they cannot be loaded in the same database (noted in the Tiger Data docs and by one community image).

### Licences

- Models: Qwen3-Embedding-0.6B Apache-2.0, bge-m3 MIT, multilingual-e5-large-instruct MIT, bge-reranker-v2-m3 Apache-2.0, ms-marco-MiniLM-L6-v2 Apache-2.0 (checked on the Hugging Face model pages).
- Data: BeIR/scifact and BeIR/scidocs are CC BY-SA 4.0. Used for evaluation only, not redistributed. Record in notices (commit 218).

### Limits

- One dataset pair, 100 queries, one run per model. Only SciFact and SCIDOCS are tested, and SCIDOCS is a subset.
- The reranker first stage is bm25s, not the dense or hybrid retriever, so the reranker gain is measured on a weaker candidate set.
- Speed numbers are one request at a time. They are not throughput.
- The Qwen3 image-caption pairing mentioned in the plan (MRMR) is not tested.

## 30. PDF parser comparison

Script: `pdf_parser_bench.py`

Commands:

```bash
uv run --group ml python spikes/pdf_parser_bench.py prepare
uv run --group ml python spikes/pdf_parser_bench.py run-all
uv run --group ml python spikes/pdf_parser_bench.py report
```

Setup, 2026-12-11, RTX 4050 6 GB. Each parser runs in its own process under a 30-minute timeout, so peak memory is measured per parser. Docling and Marker run one at a time. Marker starts a vLLM container for its Surya VLM backend, which needs about 5.6 GB of GPU memory. The first full run failed because that container was still running beside Docling. A stalled Marker worker was also killed in that session, and its container was stopped by hand.

Track A: 20 OmniDocBench page images, sampled with seed 0 from the pages that contain a table. Image input only, so pdfplumber and pypdfium2 were skipped.

| Parser | Normalised text edit distance (lower is better) | Table token recall | s per page | Load s | Peak RSS MiB |
|---|---|---|---|---|---|
| Docling | 0.569 | 0.914 | 17.29 | 2.2 | 6455 |
| Marker | 0.537 | 0.923 | 38.28 | 1.7 | 903 |

Track B: 6 real PDFs, 5 pages each, so 30 pages in total. Two ViDoRe V3 finance reports, two ViDoRe V3 computer science textbooks, and two arXiv papers. No gold text exists for these, so the columns measure yield and cost, not accuracy.

| Parser | Chars per page | Tables found | s per page | Load s | Peak RSS MiB |
|---|---|---|---|---|---|
| pdfplumber | 2348 | 2 | 0.07 | 0.0 | 128 |
| pypdfium2 | 2492 | 0 | 0.05 | 0.0 | 51 |
| Docling | 2870 | 10 | 1.00 | 2.3 | 3166 |
| Marker | 3770 | 19 | 14.06 | 2.1 | 1350 |

Notes:

- The edit distance is high for both parsers because the gold text excludes table content, while parser output includes it. Read the two rows relative to each other, not as absolute accuracy.
- Table token recall is a bag-of-words score on the table text. It is not TEDS, which this spike did not implement.
- Track B table counts are not verified. The hand check of about 5 pages (see Limits) has not been done yet.
- Marker's per-page time may include the first start of its Surya vLLM container. The spike does not separate that cost.
- Docling's Track A OCR output has no empty pages (minimum 611 characters per page), so the earlier RapidOCR warnings did not blank any page.

Licences (checked from primary pages on 2026-12-11):

- Docling code: MIT. Docling model weights: `docling-models` is CDLA-Permissive-2.0 and Apache-2.0. `docling-layout-heron` is Apache-2.0.
- Marker code: Apache-2.0. Marker weights: modified AI Pubs OpenRAIL-M. The README says free for research, personal use and startups under $5M funding or revenue, with paid terms above that. This is a risk for a public demo, and ADR 0006 has to decide it.
- pdfplumber: MIT. pypdfium2: BSD-3-Clause and Apache-2.0. rapidfuzz: MIT.
- OmniDocBench data: no licence tag. The card says "for research purposes only and not for commercial use".
- ViDoRe V3 computer science and finance: `cc-by-4.0` dataset tag. Each source PDF keeps its own licence, listed in `pdfs/metadata.csv` (not checked per file).
- arXiv 1706.03762 (Attention Is All You Need): arXiv non-exclusive distribution licence, from the page's licence link. arXiv 2407.01449 (ColPali): CC0 1.0.
- UniDoc-Bench: not used. The Hugging Face dataset returned HTTP 401 without a token, so its licence and files were not checked.

Limits:

- One run per parser. Speed is one document at a time, not throughput.
- Track A covers 20 pages and two parsers only. The sample is seeded and biased toward pages with tables.
- TEDS and per-cell accuracy were not measured. Track B has no accuracy measure at all until the hand check is done.
- UniDoc-Bench is missing, so the plan's "about 20 pages from ViDoRe V3, UniDoc-Bench and two AI/ML papers" is covered by ViDoRe V3 (finance and computer science) and two arXiv papers.

## 32. Dataset access, licences and page format

No model API calls were made for this step. Checks used Hugging Face model cards and their API (`/api/datasets/<id>`, which returns the licence tag) and the upstream GitHub repositories, on 2026-12-13. Data was not downloaded; the samples are still to be pulled by the scripts in step 33 or later.

Decision rule: a dataset is **core** if its licence allows a public, free demo and it fits the claim-verification scope. **Eval-only** means it is used offline for measurement, never shipped or redistributed. **Dropped** means it is not needed or its licence cannot be established.

| Dataset | Licence (source) | Size | Format | OCR or VLM needed | Decision |
|---|---|---|---|---|---|
| ViDoRe V3 | `cc-by-4.0` for annotations and qrels (HF card). Each document keeps its own licence in `documents_metadata["license"]` | 13,568 rows (finance_en subset); corpus subset 2.94k rows | PDFs in `pdfs/`, OCR markdown text per page, page images | No, OCR markdown is provided | Core (retrieval, evidence location). Documents are fetched by script, per-document licence checked before any reuse |
| UniDoc-Bench | `cc-by-nc-4.0` (HF card). Card also says: "generated using GPT-4.1 and should not be used to develop models that compete with OpenAI" | 1.6k questions, 8 domains, 3 to 30 page images per question | Per-page PNG, parquet metadata | Yes, for text answers from page images. Image-only | Eval-only, optional. Non-commercial terms conflict with a public demo. Needs a Hugging Face token (HTTP 401 without one) |
| MMDocRAG | HF main branch: `apache-2.0`. Upstream repo (`mmdocrag/mmdocir`): data is `CC BY-NC 4.0`, "intended and licensed for research use only", and "should abide by the policy of OpenAI". The two sources conflict | 4,055 QA pairs; 220 PDFs; 14,826 JPEG quotes | PDFs zip, JPEG zip, JSONL with text quotes | No, quotes are stored as text | Eval-only until the conflict is resolved. Treated as research-only, following the stricter upstream statement |
| SciClaimEval | `cc-by-4.0` (project site, licence field in the claim entries) | 1,664 samples from 180 papers (paper); dev set 352 pairs (shared task). The two counts differ | Tables and figures as PNG, optional LaTeX and HTML for tables; claims as JSON | Figures are image-only, so a VLM tier is needed. Tables do not need OCR, they have source | Core (table and figure claim verification) |
| SciVer | `cc-by-4.0` (HF card) | About 3,000 expert-annotated examples from 1,113 papers; four reasoning subsets | Evidence format not stated on card; check at download | Unknown until downloaded | Core. Format to confirm in step 33 |
| MuSciClaims | No licence tag and no licence text on HF or GitHub. Treated as all rights reserved | 1,515 rows in `test_set.jsonl`, test split only; figures in `paper_figures/` | JSONL with figure files (PNG and JPG) | Figures are image-only, so a VLM tier is needed | Dropped. Unlicensed, and physics, chemistry and biology rather than AI/ML. SciVer and SciClaimEval cover figure claims |
| SciFact | `cc-by-nc-2.0` (allenai card, cites its LICENSE.md). The BEIR mirror of SciFact is tagged `cc-by-sa-4.0`, which conflicts; the source card is used | Train 1,261, validation 450, test 300 claims | JSON with abstracts and rationale sentences | No, text | Eval-only (verifier calibration). The card does not say that test labels are hidden; the architecture doc says so, unverified |
| QASPER | `cc-by-4.0` (HF card) | 5,049 questions over 1,585 NLP papers | `full_text` from S2ORC, JSON. The HF repo still ships a loading script, which current `datasets` versions do not run; load the raw files instead | No, text | Core (domain fit, B-PQA corpus) |
| WikiContradict | `mit` (HF card, `ibm/Wikipedia_contradict_benchmark`). Paper lists 253 instances | Under 1K rows; CSV and JSON | Text passages | No, text | Core (conflicting-evidence handling) |
| FreshQA | Repository code `apache-2.0`. The data is a Google Sheet with no data licence; maintainers ask for corrections by comment or email | Question count not stated on the page | CSV export of the sheet | No, text | Eval-only (temporal relevance). Keep a dated snapshot. Ask maintainers about data terms |
| PAT-Questions | No licence on the GitHub repo. Files: `PAT-data/Dec2021/` and `Dec2023/` (single and multi-hop JSON) | 6,172 pairs (paper) | JSON | No, text | Dropped. Unlicensed, templated from Wikidata, and overlaps FreshQA's role |
| MRMR | `mit` on the `knowledge` subset README only. Other subsets (`corpus`, `query`, `qrels`) not checked | 1,435 examples (v2 paper) or 1,502 (v1). 23 domains | Images and text, subsets | Depends on subset | Supplementary only, not in the MVP. Its fit is weak: multimodal retrieval over 23 domains, with contradiction retrieval as one task |

BEIR SciFact and SCIDOCS (text-only sanity sets, already used in step 28): the BeIR mirror tags both `cc-by-sa-4.0`. No licence text is given. They stay in `spikes/` only and never ship.

Parsing checks (deferred from step 30, not run in this step): table TEDS on an OmniDocBench sample; DocLayNet layout check; MinerU licence check. Licence tags seen so far: DocLayNet is tagged `other` on HF (the architecture doc says CDLA-Permissive-1.0, not yet confirmed from its source); OmniDocBench has no licence field, and its card says research only (step 30 notes).

Open items:
- SciVer evidence format and SciClaimEval's sample count need a look at the actual files (step 33).
- SciFact test-label availability needs a look at the download.
- Supplementary datasets (HotpotQA, HoVer, FEVEROUS, AVeriTeC, LAB-Bench, ChartQAPro, QAMPARI) were not checked here. The architecture still marks their licences as "verify".

OCR result: no OCR is needed for the text sets (QASPER, WikiContradict, SciFact, MMDocRAG quotes) or for ViDoRe V3, which ships OCR markdown. Image-only evidence (SciClaimEval figures, UniDoc-Bench pages) needs a VLM or OCR path. That is decided in ADR 0007 (step 33) and ADR 0008 (step 35).
