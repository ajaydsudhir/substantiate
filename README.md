# Substantiate

[![CI](https://github.com/ajaydsudhir/substantiate/actions/workflows/ci.yml/badge.svg)](https://github.com/ajaydsudhir/substantiate/actions/workflows/ci.yml)

An evidence-centric, multimodal, agentic RAG system for technical questions. It answers only after it has found and checked the evidence. Each sentence of an answer links to the claim and the source passage it rests on. When the evidence is weak, outdated, contradictory or missing, the answer says so.

**Status:** `v0.1.0` is the first checkpoint. `v1.0.0` is in progress: the technical report, the public replay demo and the release tag are not done. See [Roadmap](#security-licences-roadmap).

## Contents

- [What it does](#what-it-does)
- [Run it locally](#run-it-locally)
- [Check that it works](#check-that-it-works)
- [Self-hosting](#self-hosting)
- [API](#api)
- [Architecture and decisions](#architecture-and-decisions)
- [Development and CI](#development-and-ci)
- [Results](#results)
- [Known limitations](#known-limitations)
- [Security, licences, roadmap](#security-licences-roadmap)

## What it does

Conventional RAG writes a fluent answer without checking that the passages support it. Substantiate treats that check as the main task. For each question it decomposes the query, retrieves stored and web evidence, verifies each claim against its passage, and drafts an answer from accepted claims only. Gaps, conflicts and outdated evidence trigger further bounded search or a pause for human review. A person cannot add evidence or raise the answer status.

**Answer states:** Strong, Limited, Contradictory, Outdated, Unreliable, Insufficient, None. The confidence shown with a status follows a documented rule over verified counts, independent sources, contradictions and gaps; no free-form score is invented.

**Evidence and multimodal data.** Evidence is stored at the smallest traceable unit: a passage, a table with its context, a figure with its caption, or a page region with a bounding box. Stored ViDoRe documents have page regions and boxes, and table evidence opens its page image. Web pages contribute passages and tables; web images are stored whole, without a box. The multimodal worker reads table and figure evidence when a claim needs it.

```mermaid
flowchart TD
    q["Question"] --> int["Decompose into questions"]
    int --> kb["Knowledge base"]
    kb --> plan["Plan and dispatch"]
    plan --> web["Web worker: Tavily, HTML fetch"]
    plan --> sch["Scholarly and code worker: arXiv, OpenAlex, GitHub"]
    plan --> mm["Multimodal worker: tables and figures"]
    web --> ver["Verify claim-evidence pairs"]
    sch --> ver
    mm --> ver
    ver --> ext["Extract candidate claims"]
    ext --> suff{"Sufficiency rule"}
    suff -->|"gaps, budget left"| plan
    suff -->|"conflict or outdated"| plan
    suff -->|"decision point"| rev["Human review: run paused"]
    rev --> ver
    suff -->|"sufficient or limits reached"| draft["Draft answer from accepted claims"]
```

## Run it locally

### Prerequisites

- Git
- Docker with Compose
- [uv](https://docs.astral.sh/uv/) (installs Python 3.14 for you)
- [just](https://just.systems/)
- Node.js 22 and npm (the chat frontend is built with Vite; `frontend/.nvmrc` pins Node 22)

### 1. Clone and install

```bash
git clone https://github.com/ajaydsudhir/substantiate.git
cd substantiate
uv sync                       # app and dev groups
uv sync --group ml            # required for live questions: torch, sentence-transformers, docling (large)
```

Replay mode (step 5) needs only `uv sync`. Live questions need the `ml` group: without it the embedding model cannot load, and every knowledge-base and scholarly worker fails with `ModuleNotFoundError`.

### 2. Configure `.env`

```bash
cp .env.example .env
```

Edit `.env`:

| Variable | Value |
|---|---|
| `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB` | Your choice. Used by the local Postgres container |
| `DATABASE_URL` | `postgresql://<POSTGRES_USER>:<POSTGRES_PASSWORD>@127.0.0.1:5432/<POSTGRES_DB>` for local runs |
| `API_KEYS` | Your access key, at least 32 characters, comma-separated for several. Generate one: `python -c "import secrets; print(secrets.token_urlsafe(32))"` |
| Provider keys | Optional for setup and tests. Needed to ask live questions (see [Keys and spending](#keys-and-spending)) |

The API refuses to start without `API_KEYS`.

### 3. Start Postgres and migrate

```bash
just up                       # Postgres (pgvector), in Docker. MLflow is optional (see Low-memory runs)
just migrate                  # apply database migrations
```

### 4. Run the app

```bash
just api                      # http://127.0.0.1:8000/app/
```

Open `http://127.0.0.1:8000/app/`, enter your `API_KEYS` value under **Access key**, type a question and press **Send**. The answer shows its status, claims, trace and cost. Click a claim marker (the number after a sentence) to open its source passage; tables and figures open the page image.

### 5. Or try it without keys

Replay mode serves recorded investigations. It makes no model or search calls and needs no database:

```bash
just replay                   # http://127.0.0.1:8001/app/
```

Use the recorded question: *Do dense retrievers beat BM25 zero-shot on new, out-of-domain retrieval datasets without tuning?*

### Low-memory runs

Peak resident memory of the Python process, measured on this Linux machine (CPU only):

| Mode | Peak RAM |
|---|---|
| `just replay` (no torch, no database) | about 0.45 GB |
| `just api`, first live question, default settings | about 4.0 GB |
| `just api` with `RERANKER_ENABLED=false` in `.env` | about 2.3 GB |

The live figure is the Qwen3 embedder (about 2.3 GB with torch) plus the bge reranker (about 1.7 GB, loaded on the first question that searches stored evidence). Set `RERANKER_ENABLED=false` to drop the reranker. Retrieval then ranks by the fused BM25 and dense order, so answers may change. Docling PDF ingestion is the heaviest path and was not measured.

To keep the machine responsive:

- `just up` starts Postgres only. MLflow (evaluation tracking, not used by the app) starts with `docker compose --profile mlflow up -d`.
- Close other large applications and browser tabs before a live question.
- Use `just replay` when you only need to see the app.

### Keys and spending

You pay providers with your own keys. Set a monthly spend limit on each account first.

| Variable | Used for | Needed |
|---|---|---|
| `OPENAI_API_KEY` | Cheap tier, and fallback of the strong tier | For live questions |
| `ANTHROPIC_API_KEY` | Strong tier | For live questions |
| `GEMINI_API_KEY` | Vision tier for tables and figures | For multimodal live questions |
| `TAVILY_API_KEY` | Live web search. Without it, each search reports a gap | Recommended |
| `GITHUB_TOKEN`, `SEMANTIC_SCHOLAR_API_KEY` | Higher rate limits | Optional |
| `HF_TOKEN` | Gated benchmark downloads | Only for those datasets |

A live run whose key is missing stops before any model call and names the variable, for example `missing key: set OPENAI_API_KEY in the request or in .env`.

Keys can also be entered in the frontend under **Settings → Provider keys → Save keys**. They are sent with each run, stay in the browser session only and are never stored, logged or exported by the server.

Spending limits (`src/substantiate/settings.py`, overridable in `.env`):

| Setting | Default | Meaning |
|---|---|---|
| `INVESTIGATION_COST_CAP_USD` | 0.50 | One question stops at this spend |
| `DAILY_COST_CAP_USD` | 5.00 | New questions get `429` once the UTC day reaches this |
| `KILL_SWITCH` | `false` | `true` refuses every new question with `503` |
| `RATE_LIMIT_PER_MINUTE` | 60 | Requests per key per minute |

## Check that it works

Run these with the API from step 4 running (`just api`) unless noted.

| Check | Command | Expected |
|---|---|---|
| Liveness | `curl -s http://127.0.0.1:8000/v1/health` | `{"status":"ok"}` |
| Auth gate | `curl -s -o /dev/null -w '%{http_code}' -X POST http://127.0.0.1:8000/v1/sessions` | `401` |
| Chat frontend | open `http://127.0.0.1:8000/app/` | Access gate, then the workspace |
| Missing key | ask a question with no provider key set | status `failed`, `failure` names the missing variable |
| Smoke checks | `SMOKE_BASE_URL=http://127.0.0.1:8000 uv run pytest tests/smoke -m smoke` | 4 passed, 1 skipped (question check needs a provider key) |
| Replay answer | with `just replay` running: create a session, ask the recorded question | `answered`, status `outdated`, confidence `medium` |
| Multimodal evidence | `GET /v1/evidence/{evidence_id}/image` for a table claim in replay | `200`, `image/png` |

Automated checks:

```bash
just lint                     # ruff, format check, import contracts
just typecheck                # ty
SUBSTANTIATE_TEST_DATABASE_URL=postgresql://<POSTGRES_USER>:<POSTGRES_PASSWORD>@127.0.0.1:5432/substantiate_test just test
```

Create `substantiate_test` in the local Postgres first (`docker compose exec postgres psql -U <POSTGRES_USER> -d postgres -c "CREATE DATABASE substantiate_test;"`). The test fixture drops and recreates the `persistent` and `session` schemas in that database. Never point it at a development database.

Frontend:

```bash
cd frontend
npm ci
npm run lint && npm run typecheck && npm test
npm run build && npm run budget
```

End-to-end and visual tests run in the Playwright image that CI uses, so the screenshots match. They need the replay API on port 8011 running on the host first:

```bash
(cd frontend && npm run build) && (cd . && uv run uvicorn substantiate.api.composition:replay_app --factory --host 127.0.0.1 --port 8011 &)
docker run --rm --network host -v "$PWD":/work -w /work/frontend \
  mcr.microsoft.com/playwright:v1.66.1-noble \
  bash -lc 'npm ci && npx playwright test --project=chromium'
```

Stop the background server afterwards. Default tests never call live providers.

Live provider tests spend money and are skipped by default (`uv run pytest -m live`).

## Self-hosting

This runs the stack on your own machine or server: Postgres, the API with the chat frontend, and Caddy as the only public entry point.

1. Create `.env` as above, with only the provider keys you use. Optionally set `DEMO_DOMAIN` to a domain whose DNS points at the machine. Without it, Caddy serves `localhost` with an internal certificate and browsers warn.
2. Start the production stack. Always pass the production file:

   ```bash
   docker compose -f compose.prod.yaml up -d --build
   docker compose -f compose.prod.yaml ps
   ```

3. Open `https://localhost/app/` (or `https://<DEMO_DOMAIN>/app/`).

- Only Caddy publishes ports 80 and 443. A public domain needs both ports open so Caddy can get its certificate.
- The interactive docs and `/openapi.json` are off (`API_DOCS` is false).
- Change a setting: edit `.env`, then `docker compose -f compose.prod.yaml up -d app`.
- Stop: `docker compose -f compose.prod.yaml down` keeps the data.
- **Irreversible:** `docker compose -f compose.prod.yaml down -v` also deletes the database, sessions and page images.
- Update: `git pull`, then `docker compose -f compose.prod.yaml up -d --build`. Migrations run at start.

## Reproduce an experiment

The SciFact check compares the evidence-first pipeline with the closed-book baseline B0 on 20 dev claims. It needs `OPENAI_API_KEY` and `ANTHROPIC_API_KEY`, and costs about USD 0.06.

```bash
just data scifact             # download; present files are skipped
uv run python -m substantiate.evaluation.evidence_first --dataset scifact --cap-usd 0.10 --out data/runs/reproduce-scifact
```

The run stops at the cap; run the same command again to resume. Read `data/runs/reproduce-scifact/summary.json`. Model outputs vary, so expect rates to move by a question or two out of 20.

The ViDoRe and knowledge-base stores come from `uv run --group ml python -m substantiate.ingestion.job --dataset vidore-finance` (after `just up` and `just migrate`; needs the large `ml` group).

## API

All routes live under `/v1`. The schema is in [docs/openapi.json](docs/openapi.json); a test fails when it is stale. Every route except `GET /v1/health` needs `X-API-Key` when `API_KEYS` is set. Investigation routes also need `X-Session-ID`.

| Method | Path | Purpose |
|---|---|---|
| GET | `/v1/health` | Liveness. No key needed |
| POST | `/v1/sessions` | Create a session |
| DELETE | `/v1/sessions/{session_id}` | Close a session and purge its session data |
| POST | `/v1/sessions/{session_id}/ask` | Ask a question; starts an investigation |
| GET | `/v1/investigations/{investigation_id}` | Status, stage, answer with sentences and claims, status, confidence, spend |
| GET | `/v1/investigations/{investigation_id}/events` | Server-sent progress events |
| GET | `/v1/investigations/{investigation_id}/review` | The decision a paused run waits for |
| POST | `/v1/investigations/{investigation_id}/decisions` | Send a person's decisions and resume |
| GET | `/v1/investigations/{investigation_id}/claims` | Claims with verification status and evidence |
| GET | `/v1/investigations/{investigation_id}/trace` | Trace events: stage, decision and cost per step |
| GET | `/v1/investigations/{investigation_id}/export` | The investigation record (`format` parameter) |
| GET | `/v1/evidence/{evidence_id}` | One evidence item with its source |
| GET | `/v1/evidence/{evidence_id}/image` | Page image or figure crop of an evidence item |

The schema does not yet declare the `X-API-Key` security scheme, so generated clients will not send the header.

## Architecture and decisions

| Module | Responsibility |
|---|---|
| `domain` | Schemas, enums and pure rules: sufficiency, source independence, tiers, dates, answer status, budgets. Imports nothing from the other packages |
| `llm` | Model gateway: LiteLLM behind our own `LLMClient`, validated structured output, per-call cost, budgets, record and replay. Only this package imports LiteLLM |
| `ingestion` | Fetch (address and denylist rules), parse (Docling), chunk, embed, index |
| `retrieval` | BM25, dense vectors, filters, rank fusion, reranking, search providers |
| `verification` | Claim-evidence relationships, source credibility, date checks, candidate claims |
| `agents` | Worker prompts, tools and bounds. No LangGraph imports |
| `orchestration` | The LangGraph investigation. Only this package imports LangGraph |
| `storage` | Postgres with two schemas: `persistent` (sources, evidence, embeddings) and `session` (investigations, claims, trace). Closing a session deletes only session rows |
| `api` | FastAPI routes, authentication, rate limits, export, replay |
| `web` | Chat frontend in `frontend/` (React, TypeScript, Vite), built into `src/substantiate/web` and served at `/app` |
| `evaluation` | Dataset adapters, runners, metrics, bootstrap intervals, reports |

Import rules are enforced by import-linter in CI. Fetched text and model output are untrusted: prompts pass through guards (`llm/guards.py`), and the verifier has no web access.

Design decisions are recorded as ADRs (kept on the author's machine). The ones that shape use:

| Decision | Status |
|---|---|
| LiteLLM behind our own `LLMClient`; budgets, record/replay and tiers are our code | Accepted |
| Evidence-first answers; closed-book B0 kept for comparison | Accepted and implemented |
| Human review only at fixed decision points; a person cannot raise the status or add evidence | Accepted and implemented |
| Read-only replay of recorded investigations, with no database and no model calls | Accepted and implemented |
| Vision tier Gemini 3.5 Flash-Lite | Provisional; the planned accuracy comparison has not run |

## Development and CI

```bash
uv run pre-commit install     # once per clone: file checks, ruff, ty, gitleaks before each commit
just test                     # pytest (needs SUBSTANTIATE_TEST_DATABASE_URL for database tests)
just openapi                  # regenerate docs/openapi.json after an API change
```

Tests that need the `ml` group skip with `needs the ml dependency group`. Install it with `uv sync --group ml` when you work on ingestion or embeddings.

The CI workflow (`.github/workflows/ci.yml`) runs on every push and pull request:

| Job | Checks |
|---|---|
| `frontend` | ESLint, Prettier, TypeScript, Vitest, production build, bundle budget |
| `end-to-end` | Playwright end-to-end, accessibility and visual tests, in the Playwright image |
| `quality` | Ruff lint and format, ty, import-linter, pytest against Postgres, smoke checks against the running API |
| `supply-chain` | pip-audit of the shipped packages and the licence policy |
| `secrets` | gitleaks over the full git history |

## Results

Models are set in `src/substantiate/llm/tiers.yaml`. Results come from dev subsets, one seed, with bootstrap intervals (seed 1). Full details are in the technical report, which is not yet published.

| Dataset | Result |
|---|---|
| ViDoRe V3 finance, 100 questions | Accuracy: B0 0.11 (0.06 to 0.17), B2 0.36 (0.27 to 0.45), B3 0.27 (0.18 to 0.36). B3 abstains on 28 and has higher citation precision (0.60 vs 0.34) |
| Gap set, 30 items (AI/ML) | Evidence-first answered 28, abstained on 2. Citation pass 1.00. Status agreement 0.00 with the freshness rule on, 0.50 with it off |
| SciFact, 20 claims | Evidence-first answer rate 0.90, citation pass 1.00. B0 answer rate 0.95 |
| HotpotQA, 20 questions (out of domain) | Answer F1: evidence-first 0.046, B0 0.095. The cause is not checked |

Cost per question: evidence-first about USD 0.002 to 0.007, B3 about USD 0.001, agent variants about USD 0.017.

## Known limitations

**Evidence and answers**

- The answer is only as complete as the retrieved evidence. Thin retrieval gives abstentions and qualified answers, not invented claims.
- The citation and numeric checks are automatic. No person reviews them.
- A claim gets at most one follow-up search.
- Source credibility is rule-based. The version check is not built.
- Live search results change. A recorded investigation replays exactly; it is one moment of the web.
- **Web PDFs are not read at run time.** Web and scholarly workers ingest HTML only. A PDF raises a gap. Stored PDFs are read by the ingestion job, offline.
- **Web images are whole images** with no bounding box, so a claim can cite the image but not a region of it.
- **Sources are named by origin** (a URL or dataset id) unless a publisher is recorded. Sources have no human title yet.
- **No cancel.** A running investigation cannot be stopped from the API or the UI.
- **Sessions live in the tab.** The session list is not stored on the server, and there is no route to read a session back after a reload.

**Evaluation**

- Judge agreement with human labels is 48 of 50 (kappa 0.92), on a public labelled set, not on the variants' own answers.
- Results use dev subsets and one seed; run-to-run variation is not measured. The main results come from one domain; HotpotQA is out of domain.
- Some costs are under-recorded: a paid call with no reply is not added to the budget. Recorded spend is a floor.
- Not run: the paid vision-model comparison, the PaperQA2 baseline, the DocLayNet layout check.

**Human review**

- A run waits at each decision point until someone decides, so it can be slow.
- A confirmed claim is marked as confirmed; the reviewer's confirmation is not verified evidence.
- A paused run needs its provider keys sent again when it resumes.

**Deployment**

- No hosted service is provided. Users run the project with their own keys and spend limits.
- Keys sent in a request must travel over HTTPS. The API does not refuse plain HTTP; the self-hosted stack serves HTTPS through Caddy.
- With `localhost`, Caddy's certificate is internal and browsers warn. A public domain's HTTPS path has not been checked on a live domain.
- Rate limits, the failed-key throttle, the admission lock and the daily cap hold within one API process.

**Future work (after v1.0.0)**

- ConflictBank and QAMPARI adapters (licences unclear or not found).
- Table-structure metrics (GriTS, TEDS).
- A public replay demo on a free hosting space, and a hosted instance (owner decision).
- Version checks for software claims.

## Security, licences, roadmap

**Security**

- Credentials stay in `.env`, which is git-ignored. A gitleaks pre-commit hook and a CI job block committed secrets.
- API keys are compared in constant time. Failed key checks are throttled per client address (10 per minute).
- Fetched pages are untrusted: address rules and a denylist block private targets, robots rules apply, and fetched text reaches the models as data through guards.
- Threat model: [docs/threat-model.md](docs/threat-model.md). Vulnerabilities: [SECURITY.md](SECURITY.md).

**Licences**

Code is MIT ([LICENSE](LICENSE)). The CI licence check fails on any GPL or AGPL shipped dependency. Datasets are not redistributed; some carry non-commercial or research-only terms.

**Roadmap**

| Milestone | Status |
|---|---|
| M0 to M6: scaffold, domain and storage, evaluation, ingestion, retrieval, verification, orchestration | Done |
| M7: API and inspection UI (`v0.1.0`) | Done |
| M8: datasets, gap set, ablations and the full run | Done with recorded gaps |
| M9: security and cost hardening | Done |
| M10: documentation, technical report, public replay demo, `v1.0.0` | In progress: README and self-hosting done; report, demo and release not done |

## Related work

PaperQA2, sufficient-context autoraters, SURE-RAG and TechRAG cover parts of this problem. Substantiate claims no new algorithm; it tests whether combining them under one inspectable evidence record improves verifiable answers, and at what cost.

## License

MIT. See [LICENSE](LICENSE).
