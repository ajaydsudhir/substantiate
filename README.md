<div align="center">

# Substantiate

[![CI](https://github.com/ajaydsudhir/substantiate/actions/workflows/ci.yml/badge.svg)](https://github.com/ajaydsudhir/substantiate/actions/workflows/ci.yml)
![Python 3.14](https://img.shields.io/badge/Python_3.14-3776AB?style=flat-square&logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?style=flat-square&logo=fastapi&logoColor=white)
![LangGraph](https://img.shields.io/badge/LangGraph-1C3C3C?style=flat-square&logo=langchain&logoColor=white)
![Postgres pgvector](https://img.shields.io/badge/Postgres_+_pgvector-4169E1?style=flat-square&logo=postgresql&logoColor=white)
![React](https://img.shields.io/badge/React_+_Vite-61DAFB?style=flat-square&logo=react&logoColor=black)
![Docker](https://img.shields.io/badge/Docker-2496ED?style=flat-square&logo=docker&logoColor=white)
![License MIT](https://img.shields.io/badge/License-MIT-green?style=flat-square)

**Evidence-first, multimodal, agentic question answering.** Every sentence of an answer cites a claim, and every claim links to the evidence it rests on.

[API docs](#api-docs) · [Architecture](#architecture) · [Benchmark results](#benchmark-results) · [Quick start](#quick-start) · [Docs](docs/) · [Licence](#licence)

</div>

Substantiate finds sources, reads the passages that matter, checks each claim against them, and writes answer sentences only from claims it has verified. The evidence opens in its native form: a PDF page, a table cell, an image region, a code line, or a financial fact.

> **Status:** `v0.1.0` research prototype. No hosted demo yet; run it locally (see [Quick start](#quick-start)). Read the [limitations](#limitations) before relying on an answer.

## Introduction

- **Evidence first.** Answer sentences are built only from claims the verifier marked as supported. Unsupported sentences are removed before the answer is shown.
- **Honest status.** Each answer carries one of: `strong`, `limited`, `contradictory`, `outdated`, `unreliable`, `insufficient`, `none`. A rule sets it from the evidence, not a model.
- **Multimodal sources.** Uploads and web sources become passages with spans. Tables keep their cell structure. PDF pages keep images and boxes for a visual reader.
- **Conflicts kept.** When sources disagree, both sides stay in the answer and the difference is stated.
- **Human review on request.** A run can pause at fixed decision points. The reviewer can select evidence or request more search, but cannot add evidence or change a verdict.
- **Trace and cost.** Every agent step, skipped source and model call is recorded with its cost. Each question has a spend cap; a kill switch and a daily cap protect the API.
- **Replay.** A read-only mode serves a recorded investigation with no keys, no model calls and no database.

## Screenshots

Replay mode, recorded investigation (`just replay`). The answer carries its status, confidence, cost and cited source:

![Answer with status, confidence, cost and citation](docs/screenshot-answer.png)

Opening a claim shows the passage it rests on, with the matched terms highlighted:

![Evidence view for a cited claim](docs/screenshot-evidence.png)

Settings show which provider and add-on keys are present. Names and on/off state only; key values are never shown:

![Settings with key status](docs/screenshot-settings.png)

Regenerate these with `just replay` in one terminal and `just screenshots` in another.

## Architecture

A question enters the API, becomes a LangGraph investigation, and leaves only as an answer whose sentences cite verified evidence. Deterministic code decides routing, budgets, storage and the citation rule. Models only read, judge and write.

```mermaid
flowchart TD
    User([Chat frontend or API client]) -->|question, provider keys| API[FastAPI<br/>auth, rate limit, spend caps, kill switch]
    API --> Graph[LangGraph investigation<br/>deterministic routing]

    Graph --> Intake[Interpret and decompose<br/>LLM: question to claims]
    Intake --> Scout[Scout<br/>search routes: stored knowledge, web, scholarly, domain APIs]
    Scout --> Acq[Acquirer<br/>fetch, snapshot, parse, chunk, span, embed, index]
    Acq --> Store[(Postgres + pgvector<br/>persistent and session schemas)]
    Store --> Retr[Retrieval<br/>BM25 + dense, RRF fusion, cross-encoder reranker]
    Retr --> Reader[Reader<br/>passages; visual reader for pages, charts and tables]
    Reader --> Verifier[Verifier<br/>relationship label per claim and evidence]
    Verifier --> Assess[Sufficiency rule<br/>status and gaps, no model]
    Assess -->|more search needed| Scout
    Assess -->|optional pause| Review[Human review<br/>select evidence or request search]
    Review --> Graph
    Assess --> Writer[Writer<br/>answer sentences from accepted claims]
    Writer --> Cite[Citation check<br/>deterministic, removes unsupported sentences]
    Cite --> Answer([Answer with citations, status, cost and trace])

    LLM[LLM gateway<br/>LiteLLM, tiers, budgets, record and replay] -.-> Intake
    LLM -.-> Reader
    LLM -.-> Verifier
    LLM -.-> Writer
```

| Agent | Owns | Model calls | Does not |
|---|---|---|---|
| Orchestrator | Routing, budgets, stop, pause for review | None (graph code) | Search, read, judge, write |
| Scout | Candidate sources, ranked by relevance and reputability | Search APIs only | Read full text, judge |
| Reader | Passages and, for visual sources, page and figure readings | Yes (vision tier for images) | Judge support, write |
| Verifier | Relationship label (supports, contradicts, partial) per claim and evidence | Yes (cheap tier) | Search, write |
| Writer | Candidate claims and answer sentences | Yes (strong tier) | Accept claims, add evidence |
| Citation check | Pass or fail per answer sentence | None (rule) | Repair sentences |

**Model tiers** (`src/substantiate/llm/tiers.yaml`, in fallback order): cheap `openai/gpt-6-luna`; vision `gemini/gemini-3.5-flash-lite`; strong `anthropic/claude-haiku-5-5`, then `openai/gpt-6-luna`. Embeddings use `Qwen/Qwen3-Embedding-0.6B` and the reranker `BAAI/bge-reranker-v2-m3` (ADR 0005), both run locally.

**Session and access.** When `API_KEYS` is set, every route except `GET /v1/health` needs `X-API-Key`. Session and investigation routes also need `X-Session-ID`. Uploads are scoped to their session, encrypted at rest when `SUBSTANTIATE_DATA_KEY` is set, and removed when the session closes.

### Design decisions

The full decision records are in [docs/adr.md](docs/adr.md). The ones that shape the code:

- Answers are built from verified claims, not free text (ADR 0017).
- Orchestration is a LangGraph graph, and only that package imports LangGraph (ADR 0009). Import rules are enforced by `import-linter` in `just lint`.
- All model calls go through one LiteLLM gateway with budgets and record/replay (ADR 0003). Only that package imports LiteLLM.
- Hybrid retrieval with reciprocal rank fusion (k=60) and a cross-encoder reranker (ADR 0005).
- Background runs can use a Postgres job queue and worker processes (ADR 0024).

## Project structure

```
src/substantiate/
  domain/         Schemas and pure rules. Imports nothing else in the application
  llm/            Gateway to hosted model APIs (LiteLLM), tiers, budgets, record and replay
  sources/        Source descriptors; a source is enabled only when its key is present
  ingestion/      Fetch, snapshot, parse, chunk, span, embed and index
  retrieval/      Keyword and dense search, RRF fusion, reranking, provider adapters
  verification/   Relationship checks, quote check, credibility, citation check, calibration
  agents/         Agent roles: Scout, Reader, Writer and their tools
  orchestration/  LangGraph investigation and ablation variants
  storage/        Postgres schemas, job table, repositories
  worker.py       Queue worker (RUN_MODE=queue)
  api/            FastAPI routes, auth, rate limits, export, replay, web bundle
  evaluation/     Dataset adapters, baselines, metrics, reports
frontend/         React and Vite chat UI (built into src/substantiate/web)
migrations/       Alembic database migrations
replay/           Recorded investigations and page images for `just replay`
data/gapset/      Gap-set items, topics, annotation guide and datasheet
docs/             ADRs, API keys, threat model, self-hosting, OpenAPI schema
tests/            Unit, integration, security, worker and smoke tests
spikes/paperqa2/  Separate environment for the PaperQA2 baseline
scripts/          Licence policy check (used by `just supply-chain`)
docker/           Postgres init script, Caddy config, MLflow image
```

## Benchmark results

Numbers come from the final run (`data/runs/final-274/`, git-ignored) unless a row is labelled as an earlier run. They were checked against the raw JSON files named in the run notes.

**Setup.** ViDoRe v3 finance (dev, 100 questions, seed 1) for closed-book and RAG; 95% intervals are bootstrap intervals from the runner. Generator: `anthropic/claude-haiku-5-5`. Judge: `openai/gpt-6-luna`. Verifier: `anthropic/claude-haiku-5-5` unless noted. Abstentions count as wrong in accuracy. Citation precision is the share of passages given to the answerer that sit on a gold page (no model call); it is not the cited-sentence precision that ALCE uses. Total spend of the final run: about USD 0.99 of the USD 2.00 approved.

### 1. Baselines and verification (ViDoRe v3 finance dev, n = 100)

| Variant | Description | Accuracy (95% CI) | Answered / abstained | Citation precision |
|---|---|---|---|---|
| **B0** closed-book | Generator answers from its own knowledge, no retrieval | 0.11 (0.06 to 0.17) | 100 / 0 | not defined |
| **B2** hybrid RAG | Keyword + dense, RRF, reranker, answer from passages | 0.36 (0.27 to 0.45) | 100 / 0 | 0.34 (0.29 to 0.40) |
| **B3** hybrid + verification | B2 plus per-claim verifier; abstains when unsupported | 0.27 (0.18 to 0.36) | 72 / 28 | 0.60 (0.50 to 0.69) |
| B3 minus B2 | Paired difference | −0.09 (−0.15 to −0.03) | | |

Sensitivity to the verifier and the run (same questions):

| Run | Verifier | B2 accuracy | B3 accuracy | B3 minus B2 |
|---|---|---|---|---|
| Final run | `anthropic/claude-haiku-5-5` | 0.36 | 0.27 | −0.09 (−0.15 to −0.03) |
| Second verifier (run folder `final-tier`) | `openai/gpt-6-luna` | 0.31 (0.22 to 0.40) | 0.30 (0.21 to 0.39) | −0.01 (−0.06 to 0.03) |
| Earlier run, older code | `anthropic/claude-haiku-5-5` | 0.31 (0.22 to 0.40) | 0.26 (0.18 to 0.34) | −0.05 (−0.12 to 0.02) |

**Reading.** On this set, verification lowers accuracy because B3 abstains on 28 questions. It raises citation precision from 0.34 to 0.60, so the answers it gives are better supported. The B3 minus B2 gap is negative in every run and shrinks to −0.01 with the second verifier, so no accuracy gain is claimed. Per-passage support: lenient answer-with-support is 0.95 for B2 and 0.99 for B3; strict per-passage unsupported is 0.91 for B2 against 0.68 for B3 on the second-verifier run.

### 2. Agent ablation (ViDoRe v3 finance dev, 10 questions) — incomplete

| Variant | Accuracy (n) | Status |
|---|---|---|
| B3 verified RAG | 0.20 (10) | Complete |
| B4 single agent | 0.40 (5) | **Incomplete**: stopped by the per-variant budget of USD 0.1312 after 5 of 10 answers |
| B5 orchestrator | 0.60 (5) | **Incomplete**: same budget stop |
| B6 with contradiction node | 0.40 (5) | **Incomplete**: same budget stop |

An earlier complete run on older code (not the final code) gave B3 0.20 (10), and B4, B5 and B6 each 0.10 (10). The two sets of B4 to B6 numbers disagree, so no ranking of the agent variants is supported yet. The aborted partial answers are in `data/runs/final-274/agents/`.

### 3. Evidence-first answers against closed-book (B0)

| Dataset (n) | Measure | Evidence-first | B0 |
|---|---|---|---|
| Gap set, 30 items, freshness rule on (730 days) | Status agreement with gold | 0.00 | n/a |
| | Answer rate: insufficient (10) / limited (18) / outdated (2) | 0.80 / 1.00 / 1.00 | 1.00 in each group |
| | Abstention on insufficient items | 0.20 | n/a |
| | Cost per answer (USD) | 0.0064 / 0.0065 / 0.0020 | 0.0001 |
| Gap set, freshness rule off (earlier run) | Status agreement with gold | 0.50 (0.33 to 0.67) | n/a |
| SciFact dev (20 claims, no gold status) | Answer rate / abstention | 0.90 / 0.15 | 0.95 |
| | Citation pass / unsupported sentences | 1.00 / 0.00 | n/a |
| | Cost per answer (USD) | 0.0029 | 0.0002 |
| HotpotQA (20 questions, out of domain) | Token F1 | **0.046 (0.029 to 0.065)** | 0.095 (0.063 to 0.133) |
| | Answer rate / abstention | 0.90 / 0.10 | 1.00 |
| | Citation pass / unsupported sentences | 1.00 / 0.00 | n/a |

**Reading.** Evidence-first refuses on some items, so it cannot match closed-book on answer rate. On the gap set, its status never agreed with gold (0.00), and the freshness rule moves answers to `outdated`, which the gold labels do not. Turning the freshness rule off raised agreement to 0.50 in an earlier run. On HotpotQA, closed-book scores higher on token F1. The cause is not yet checked; token F1 favours short gold answers. Every evidence-first sentence carries a passing citation, but the quote check is not yet on the answer path (see [limitations](#limitations)).

### 4. Retrieval baselines (nDCG@10, 100 queries, 95% bootstrap CI)

B1 is dense only (Qwen3-Embedding-0.6B). The keyword-only row is BM25 (bm25s). B2 is the full pipeline: keyword + dense, RRF (k=60), then the bge reranker over the top 30 fused candidates. The other rows switch one component off.

| Variant | ViDoRe v3 finance (469 gold pages, pool 41,529) | BEIR SciFact (pool 5,183) | BEIR SCIDOCS (pool 5,464) |
|---|---|---|---|
| **B1** dense only | 0.380 (0.323 to 0.438) | 0.718 (0.640 to 0.790) | 0.366 (0.316 to 0.418) |
| keyword only | 0.105 (0.071 to 0.144) | 0.731 (0.662 to 0.795) | 0.267 (0.217 to 0.317) |
| **B2** full | **0.430** (0.375 to 0.486) | **0.785** (0.716 to 0.849) | 0.291 (0.246 to 0.337) |
| B2 without keyword | 0.429 (0.372 to 0.489) | 0.770 (0.698 to 0.837) | 0.304 (0.259 to 0.350) |
| B2 without dense | 0.208 (0.155 to 0.268) | 0.793 (0.724 to 0.856) | 0.283 (0.238 to 0.330) |
| B2 without fusion | 0.430 (0.374 to 0.486) | 0.785 (0.715 to 0.849) | 0.291 (0.245 to 0.338) |
| B2 without reranker | 0.326 (0.273 to 0.381) | 0.773 (0.703 to 0.837) | 0.333 (0.282 to 0.385) |
| B2 minus B1 (paired) | +0.050 (+0.007 to +0.093) | +0.068 | −0.075 |

**Reading.** On ViDoRe, the full pipeline beats dense-only, and the reranker adds +0.105. On SCIDOCS the full pipeline is worse than dense-only (−0.075), and the reranker lowers it (−0.042 against the fused order). Reciprocal rank fusion adds nothing measurable on any set (difference ≤ 0.001). Keyword-only beats dense-only on SciFact. The SciFact and SCIDOCS rows are single-seed, 100-query samples; treat differences under about 0.05 as noise.

### 5. Visual retrieval (ViDoRe v3 finance pages, pool 2,942 pages, 100 queries)

| Variant | nDCG@10 (95% CI) | Recall@10 | ms per query |
|---|---|---|---|
| text BM25 | 0.149 (0.104 to 0.198) | 0.199 | 37 |
| text dense (Qwen3-0.6B) | **0.385** (0.323 to 0.447) | 0.439 | 78 |
| text fusion | 0.348 (0.293 to 0.406) | 0.401 | 83 |
| fusion, then visual MaxSim rerank (top 30) | 0.327 (0.271 to 0.386) | 0.427 | 165 |
| visual mean-pool only | 0.013 (0.001 to 0.032) | 0.022 | 17 |
| visual two-stage, K = 30 / K = 100 | 0.035 / 0.070 | 0.038 / 0.071 | 104 / 213 |
| visual exact MaxSim, all pages | 0.281 (0.218 to 0.341) | 0.348 | 3,248 |

Visual encoder: `ModernVBERT/colmodernvbert-merged`. **Reading.** The visual encoder does not beat text dense retrieval on these pages. The visual MaxSim rerank lowers nDCG@10 from 0.348 to 0.327 (point estimates; the intervals overlap). This benchmark shows no gain from the visual path.

### 6. Verifier and judge calibration (gold labels)

| Dataset (scored) | Haiku macro-F1 (accuracy) | gpt-6-luna macro-F1 (accuracy) |
|---|---|---|
| SciClaimEval task 1 (469) | 0.707 (0.666 to 0.744) (0.574) | 0.683 (0.640 to 0.719) (0.537) |
| SciFact dev (338) | 0.732 (0.691 to 0.772) (0.559) | 0.710 (0.661 to 0.750) (0.533) |
| SciVer validation (291) | 0.641 (0.586 to 0.694) (0.526) | 0.552 (0.493 to 0.607) (0.402) |
| MuSciClaims (0 scored) | not scored: 1,010 items are image-only | not scored |

Judge calibration: `openai/gpt-6-luna` against human labels on the DataRobot judge-eval train split (n = 50, seed 1): agreement 0.96 (48 of 50), Cohen's kappa 0.92, macro-F1 0.96. This measures the judge on a different dataset. Judge error on ViDoRe answers is not measured.

### 7. Ingestion

| Dataset | Documents | Units (pages for ViDoRe) | Result |
|---|---|---|---|
| UniDoc finance, run 1 and run 2 | 114 | 38,317 and 38,313 units | 114 of 114 ingested in both runs, 0 failed |
| ViDoRe v3 finance | 6 | 12,220 units, 2,942 pages | Run 2 identical to run 1 |
| ViDoRe v3 computer science | 2 | 3,495 units, 1,360 pages | Ingested |

The benchmark does not measure OCR or image description accuracy.

### Result notes

- **Baseline value.** An earlier B0 run gave 0.12 (12 of 100), and an older summary reports it. The final run gives 0.11 (11 of 100). This README uses the final run.
- **Superseded runs.** Results from earlier code are labelled where used. Earlier numbers for evidence-first on SciFact and HotpotQA (0.95 answer rate, and HotpotQA F1 0.090 and 0.034) were superseded by the final run.
- **Not run:** open-web recordings with live search, contradiction and temporal runs on the final code, FEVEROUS (no gold text in this copy), the PaperQA2 baseline (its environment is in `spikes/paperqa2/`; no result file exists), a human review session, and judge agreement on ViDoRe answers.

### Reproduce the results

Run these after [Quick start](#quick-start) steps 1 to 3 (database up, `.env` set). Paid commands use model APIs and need the keys in [API keys and sources](#api-keys-and-sources). Each paid command stops at its `--cap-usd`.

```bash
uv sync --group ml                                         # local embedder, reranker, parsers
just data                                                  # download benchmark data to data/raw (gated sets need HF_TOKEN)
uv run python -m substantiate.ingestion.job --dataset vidore-finance   # ingest ViDoRe finance into Postgres
uv run python -m substantiate.ingestion.job --dataset vidore-cs

# Retrieval baselines (no model answers; local models only)
uv run python -m substantiate.evaluation.retrieval_bench vidore
uv run python -m substantiate.evaluation.retrieval_bench beir scifact
uv run python -m substantiate.evaluation.retrieval_bench beir scidocs
uv run python -m substantiate.evaluation.visual_bench      # visual retrieval; no paid API

# Paid: closed-book, RAG and verification (USD caps)
uv run python -m substantiate.evaluation.b0 --size 100 --seed 1 --cap-usd 0.10
uv run python -m substantiate.evaluation.verified_rag_bench --size 100 --seed 1 --cap-usd 0.50
uv run python -m substantiate.evaluation.agent_bench --size 10 --seed 1 --cap-usd 0.75

# Paid: evidence-first against B0
uv run python -m substantiate.evaluation.evidence_first --dataset gapset --cap-usd 0.25
uv run python -m substantiate.evaluation.evidence_first --dataset scifact --cap-usd 0.10
uv run python -m substantiate.evaluation.evidence_first --dataset hotpotqa --cap-usd 0.10

# Paid: calibration of the verifier and the judge
uv run python -m substantiate.verification.calibration --cap-usd <USD>   # choose a cap; see --help
uv run python -m substantiate.evaluation.calibration --size 50 --seed 1
```

Outputs go to `data/runs/`. Compare your summary JSON with the raw files named above. Model outputs vary between runs, so expect accuracy to move by a few questions out of 100.

## Quick start

Tested on Linux with Python 3.14.10, uv 0.14, just 1.45, Node 22 and Docker Compose v2. macOS uses the same commands with Homebrew for the tools.

### 1. Install the tools

```bash
# uv: manages Python 3.14 and dependencies
curl -LsSf https://astral.sh/uv/install.sh | sh

# just: runs the project commands (pick one)
uv tool install rust-just        # or: brew install just, or: sudo apt install just

# Node 22 for the frontend build (version in frontend/.nvmrc)
nvm install 22 && nvm use 22     # or: brew install node@22

# Docker with Compose v2: runs Postgres (check with: docker compose version)
```

Local embedding, reranking and PDF parsing need the `ml` group, which installs PyTorch and the parsers (a large download). Run `uv sync --group ml` once, and the models download from Hugging Face on first use.

### 2. Get the code and install dependencies

```bash
git clone https://github.com/ajaydsudhir/substantiate.git
cd substantiate
uv sync                          # Python 3.14 and app + dev dependencies (from uv.lock)
cd frontend && npm ci && cd ..   # frontend packages (also run by `just api`)
```

### 3. Configure

```bash
cp .env.example .env
uv run python -c "import secrets; print(secrets.token_urlsafe(32))"   # copy the output into API_KEYS
```

Edit `.env`:

| Variable | Set to |
|---|---|
| `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB` | Your local database credentials. Compose refuses to start without them |
| `DATABASE_URL` | `postgresql://<POSTGRES_USER>:<POSTGRES_PASSWORD>@127.0.0.1:5432/<POSTGRES_DB>` with the same values |
| `API_KEYS` | The generated value. The API refuses to start in production without it |
| Provider keys | Only for live questions. See [API keys and sources](#api-keys-and-sources) |

Never commit `.env`. It is git-ignored, and the pre-commit hook scans for secrets.

### 4. Start the database and the API

```bash
just up          # Postgres with pgvector on 127.0.0.1:5432 (docker compose up -d postgres)
just migrate     # apply database migrations (alembic upgrade head)
just api         # builds the web UI, then serves http://127.0.0.1:8000/app/
```

Open `http://127.0.0.1:8000/app/`, enter the `API_KEYS` value under **Access key**, add provider keys under **Settings**, and ask a question.

### 5. Try it without keys or a database

```bash
just replay      # http://127.0.0.1:8001/app/  (no database, no model calls)
```

Replay serves one recorded investigation. Ask it:

> Do dense retrievers beat BM25 zero-shot on new, out-of-domain retrieval datasets without tuning?

Expected: status `answered`, answer status `outdated`, confidence `medium`, spend about USD 0.002 (checked against the replay API).

### 6. Optional: queue worker

For long runs, the API hands questions to queue workers instead of running them in-process:

```bash
# in .env: RUN_MODE=queue
just api         # terminal 1
just worker      # terminal 2; start more copies to scale
```

### 7. Run the checks

```bash
uv run pre-commit install    # once per clone: file checks, ruff, ty and gitleaks before each commit
just lint                    # ruff check, ruff format check, import contracts
just typecheck               # ty
just test                    # builds the frontend, then pytest (no smoke tests)
cd frontend && npm run lint && npm run typecheck && npm test && npm run build && npm run budget
```

`just test` needs the database. Its fixtures drop and recreate the `persistent` and `session` schemas in the test database, so create a separate one first and never point it at your development database:

```bash
docker compose exec postgres psql -U <POSTGRES_USER> -d postgres -c "CREATE DATABASE substantiate_test;"
SUBSTANTIATE_TEST_DATABASE_URL=postgresql://<USER>:<PASSWORD>@127.0.0.1:5432/substantiate_test just test
```

Smoke tests check a running stack: `SMOKE_BASE_URL=http://127.0.0.1:8000 uv run pytest tests/smoke -m smoke`.

### 8. Self-host

[docs/self-hosting.md](docs/self-hosting.md) covers the production stack: Postgres, API, workers and Caddy for HTTPS. Short form: `docker compose -f compose.prod.yaml up -d --build`.

## API keys and sources

Each source uses an API key or runs without one. A source whose key is missing is skipped for the run, and the trace lists it. Full instructions for each key: [docs/api-keys.md](docs/api-keys.md).

| Kind | Keys | Behaviour |
|---|---|---|
| Keyless | None | Always on, for example arXiv, OpenAlex, PubMed, SEC EDGAR, World Bank |
| Base | `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, `GEMINI_API_KEY`, `TAVILY_API_KEY` | Required for a live question. The error names any missing variable and no run starts |
| Add-on | One per domain, for example `FRED_API_KEY`, `COURTLISTENER_TOKEN`, `CENSUS_API_KEY`, `HF_TOKEN` for gated datasets | Optional. Unlocks that domain's sources |

Add-on domains: finance, healthcare, law, government statistics, environment, sports, patents, datasets, code, scholarly and web.

Keys entered in the browser are sent with each run, kept in that browser tab only, and never stored, logged or exported by the server. **Settings → Key status** shows names and on/off only.

Key settings (defaults in `src/substantiate/settings.py`):

| Setting | Default | Meaning |
|---|---|---|
| `API_KEYS` | (required in production) | Comma-separated access keys |
| `INVESTIGATION_COST_CAP_USD` | `0.50` | One question stops at this spend |
| `DAILY_COST_CAP_USD` | `5.00` | New questions get `429` once the UTC day reaches this total |
| `KILL_SWITCH` | `false` | `true` refuses new questions with `503` |
| `RATE_LIMIT_PER_MINUTE` | `60` | Requests per key per minute, counted per API process |
| `RUN_MODE` | `inprocess` | `queue` hands questions to `just worker` processes |
| `RERANKER_ENABLED` | `true` | `false` saves about 1.7 GB of RAM |
| `MAX_UPLOAD_BYTES` | 25 MiB | Upload size limit |
| `HEALTH_RECORDS_ENABLED` | `false` | Health-record parsing stays off until the sensitive-data policy is approved |
| `API_DOCS` | `false` | Turns on the interactive API docs when keys are set |

## API docs

The API follows the OpenAPI standard and FastAPI generates its docs. Every route is under `/v1`. The committed schema is [docs/openapi.json](docs/openapi.json); a test fails when it is stale (`just openapi` regenerates it).

**How to view them:**

| Doc | URL | Available when |
|---|---|---|
| Swagger UI (interactive) | `http://127.0.0.1:8000/docs` | `API_KEYS` is empty, or `API_DOCS=true` in `.env` |
| ReDoc | `http://127.0.0.1:8000/redoc` | Same as Swagger UI |
| OpenAPI JSON | `http://127.0.0.1:8000/openapi.json` | Same as Swagger UI |

With `just replay` on port 8001, the docs are on, because replay has no keys. Authenticated calls need the `X-API-Key` header (when keys are set) and `X-Session-ID` (for session and investigation routes).

| Method | Path | Purpose |
|---|---|---|
| GET | `/v1/health` | Liveness |
| GET | `/v1/sources/status` | Which sources the keys in use enable |
| POST | `/v1/sessions` | Create a session |
| GET | `/v1/sessions/{session_id}` | Read a session |
| DELETE | `/v1/sessions/{session_id}` | Close a session and purge its investigations and uploads |
| POST | `/v1/uploads` | Upload a file to the session (`X-Filename` header, raw body) |
| GET | `/v1/uploads/{sha256}/document` | Stored document of an upload |
| POST | `/v1/sessions/{session_id}/ask` | Start an investigation, body `{"query": "..."}` |
| GET | `/v1/investigations/{id}` | Status, answer, claims, answer status, confidence, spend |
| GET | `/v1/investigations/{id}/events` | Server-sent progress events |
| GET | `/v1/investigations/{id}/review` | The decision a paused run is waiting for |
| POST | `/v1/investigations/{id}/decisions` | Send review decisions and resume |
| POST | `/v1/investigations/{id}/cancel` | Stop a run; spend so far is kept |
| GET | `/v1/investigations/{id}/claims` | Claims with status and evidence |
| GET | `/v1/investigations/{id}/trace` | Trace events: agent, stage, decision, cost |
| GET | `/v1/investigations/{id}/export` | Full investigation record |
| GET | `/v1/evidence/{id}` | Evidence with span and source |
| GET | `/v1/evidence/{id}/image` | Page image or figure crop |
| GET | `/v1/evidence/{id}/snapshot` | Stored snapshot of the source |

Example against replay (no key, no database):

```bash
SID=$(curl -s -X POST http://127.0.0.1:8001/v1/sessions | python3 -c 'import sys,json;print(json.load(sys.stdin)["id"])')
IID=$(curl -s -X POST http://127.0.0.1:8001/v1/sessions/$SID/ask -H 'content-type: application/json' \
  -d '{"query":"Do dense retrievers beat BM25 zero-shot on new, out-of-domain retrieval datasets without tuning?"}' \
  | python3 -c 'import sys,json;print(json.load(sys.stdin)["investigation_id"])')
curl -s -H "X-Session-ID: $SID" http://127.0.0.1:8001/v1/investigations/$IID
```

Poll the last call until `status` is `answered`.

## Limitations

- **Quote check is not on the answer path yet.** The code that checks a quote against its span exists (`verification/quote.py`) but the answer path does not call it. Support is the verifier model's verdict on a whole passage.
- **Source tiers do not change ranking.** Tiers (primary, secondary, tertiary) are used in conflict and acceptance logic. The tier weight in the reranker is not connected, so ranking is by relevance.
- **Evidence is only as complete as retrieval.** Thin retrieval gives qualified answers or abstentions, not invented claims.
- **Verifier and judge are measured on other sets.** The verifier's macro-F1 is 0.55 to 0.73 on gold-labelled scientific claims, and the judge is calibrated on a different dataset.
- **Agent ablation is incomplete.** B4 to B6 have 5 of 10 answers on the final code, so no ranking of agent variants is claimed.
- **Retrieval results are single-seed, 100-query samples.** Differences under about 0.05 are not reliable.
- **Visual retrieval does not beat text retrieval here.** This benchmark shows no gain from the visual path.
- **Live sources change.** A recorded investigation replays exactly. The live web does not.
- **Costs can be under-recorded** when a paid call returns no reply. Recorded spend is a floor.
- **Review is blocking.** A paused run waits until someone decides.
- **Rate limits and the failed-key throttle are per API process.** Several API processes each keep their own counts.
- **Replay answers only its recorded question.**
- **Images, audio and video are stored but not parsed on upload.** Text, CSV/XLSX, structured data, code, email and Office files parse on upload. PDFs parse through the Docling parser in the `ml` group.
- **No hosted demo.** The repository does not deploy a public instance.
- **Sensitive records.** Health-record parsing is off by default and needs an approved sensitive-data policy ([docs/security/sensitive-data.md](docs/security/sensitive-data.md)).

## Future work

- Put the quote check on the answer path, so each cited span is matched to the quoted text.
- Connect the source-tier weight to ranking, and measure its effect.
- Finish the agent ablation (B4 to B6) on the full 10 questions, with budget approval.
- Run the PaperQA2 baseline and add it to the results table.
- Measure judge agreement on ViDoRe answers, not only on a different dataset.
- Repeat the benchmarks with more questions and several seeds, and report intervals on every comparison.
- Re-test the freshness rule against gold labels, and decide whether `outdated` should apply.
- Improve the visual path (page encoder and late-interaction scoring) before using it in answers.
- Publish a hosted demo with the self-hosted stack.

## Security

- Secrets stay in `.env` (git-ignored). A gitleaks hook and a CI job block committed secrets.
- API keys are compared in constant time. Failed key checks are throttled per client address.
- Uploads and fetched pages are untrusted. Fetched pages pass address and denylist checks, robots rules and size limits.
- Model inputs treat external content as data, not instructions. The test suite includes an injection suite (`tests/security/`).
- Threat model: [docs/threat-model.md](docs/threat-model.md). Reporting: [SECURITY.md](SECURITY.md).

## Related work and comparison baselines

Substantiate does not claim a new algorithm. It tests whether combining these ideas under one inspectable evidence record improves verifiable answers, and at what cost. The table lists the published systems and metrics it should be compared with, and whether each one is already in this repository.

| Baseline or metric | Paper | What it does | Relevance here | Status |
|---|---|---|---|---|
| PaperQA2 | [arXiv 2409.13740](https://arxiv.org/abs/2409.13740) | Agentic RAG over scientific papers with citations; evaluated on LitQA2 | Closest system to this one (agentic RAG with cited answers) | Environment in `spikes/paperqa2/`; adapter `evaluation/paperqa_baseline.py`; **not run** |
| Self-RAG | [arXiv 2310.11511](https://arxiv.org/abs/2310.11511) (ICLR 2024) | Trained model that decides when to retrieve and critiques its own output with reflection tokens | Baseline for self-critique and per-segment support | **Not implemented**; needs a trained checkpoint and GPU |
| CRAG (Corrective RAG) | [arXiv 2401.15884](https://arxiv.org/abs/2401.15884); [code](https://github.com/HuskyInSalt/CRAG) | Retrieval evaluator that chooses Correct, Incorrect or Ambiguous, with a web-search fallback | Baseline for the sufficiency gate and its fallback | **Not implemented** |
| Sufficient context | [arXiv 2411.06037](https://arxiv.org/abs/2411.06037) (ICLR 2025) | Autorater for whether context is sufficient; selective generation uses it to abstain | Same question as the evidence grader; source of the refusal metric | Conceptually covered by the grader; **no autorater comparison run** |
| SURE-RAG | [arXiv 2605.03534](https://arxiv.org/abs/2605.03534) | Verifier that labels supported, refuted or insufficient over the whole evidence set, and abstains unless support is established | Closest recent system to the verifier (B3) | **Not implemented**; preprint, code availability not checked |
| ALCE | [arXiv 2305.14627](https://arxiv.org/abs/2305.14627) (EMNLP 2023); [code](https://github.com/fallcat/ALCE) | Benchmark and automatic metrics for citation quality of generated text | Standard definitions for citation precision and recall | Our citation precision is the share of passages given to the answer that are gold (`evaluation/verified_rag_bench.py`); **not compared to ALCE's metrics** |
| FActScore | [arXiv 2305.14251](https://arxiv.org/abs/2305.14251) (EMNLP 2023); [code](https://github.com/shmsw25/FActScore) | Factual precision of long-form text: split into atomic facts and check each against a source | Factual-precision metric for long answers | **Not run** |
| ColPali | [arXiv 2407.01449](https://arxiv.org/abs/2407.01449) (ICLR 2025) | Page-image retrieval with a vision-language model and late interaction, evaluated on ViDoRe | Baseline for the visual retrieval path (ours uses a different encoder) | **Not run**; visual results above use `ModernVBERT/colmodernvbert-merged` |

In-repo baselines that are already run: closed-book (B0), dense only (B1), hybrid without verification (B2), and the agent variants (B4 to B6, incomplete). See the sections above.

## Licence

Code is MIT, see [LICENSE](LICENSE). Dependencies, models and datasets keep their own terms, listed in [THIRD_PARTY.md](THIRD_PARTY.md). The CI licence check fails on GPL or AGPL packages that the CPU image ships.

## AI acknowledgement

This project was built with AI coding assistance (Claude Code, with Claude models). The author designed the architecture, reviewed and ran the code and tests, and checked the reported numbers against the raw run files. Several language models are runtime components (listed in [Architecture](#architecture)), and their judgements are measured against gold labels rather than assumed correct. Any AI-drafted text in the docs was reviewed by the author.

## Author

Built by **Ajay D. Sudhir** ([@ajaydsudhir](https://github.com/ajaydsudhir)).
