# Substantiate

[![CI](https://github.com/ajaydsudhir/substantiate/actions/workflows/ci.yml/badge.svg)](https://github.com/ajaydsudhir/substantiate/actions/workflows/ci.yml)

Evidence-first, multimodal, agentic question answering. Substantiate finds sources, reads the passages that matter, checks them, and writes answer sentences only from evidence it has checked. Each sentence carries a citation to a claim and its evidence. The evidence opens in its native form: a PDF page, a table cell, an image region, a code line or a financial fact.

**Status:** `v0.1.0` released. `v1.0.0` in progress. This is a research prototype, not a hosted service. See [Limitations](#limitations).

## Contents

- [Architecture](#architecture)
- [Features](#features)
- [Quick start](#quick-start)
- [Keys and sources](#keys-and-sources)
- [Configuration](#configuration)
- [API](#api)
- [Results](#results)
- [Development](#development)
- [Self-hosting](#self-hosting)
- [Security](#security)
- [Limitations](#limitations)
- [Related work and licence](#related-work-and-licence)

## Architecture

A question enters the API, becomes a LangGraph investigation, and leaves only as an answer whose sentences cite verified evidence. A deterministic layer sits between the models and the answer: it decides routing, budgets, storage and the citation rule.

```mermaid
flowchart TD
    User([Chat frontend or API client]) -->|question, provider keys| API[FastAPI<br/>auth, rate limit, spend caps, kill switch]
    API --> Graph[LangGraph investigation<br/>deterministic routing]

    Graph --> Intake[Interpret and decompose<br/>LLM: question to claims]
    Intake --> Scout[Scout<br/>search routes: stored knowledge, web, scholarly, domain APIs]
    Scout --> Acq[Acquirer<br/>fetch, snapshot, parse, chunk, span, embed, index]
    Acq --> Store[(Postgres + pgvector<br/>persistent and session schemas)]
    Store --> Retr[Retrieval<br/>BM25 + dense, fusion, optional reranker]
    Retr --> Reader[Reader<br/>passages; visual reader for charts, tables, diagrams]
    Reader --> Verifier[Verifier<br/>relationship label per claim and evidence]
    Verifier --> Assess[Sufficiency rule<br/>status and gaps, no model]
    Assess -->|more search needed| Scout
    Assess -->|optional pause| Review[Human review<br/>select evidence or request search]
    Review --> Graph
    Assess --> Writer[Writer<br/>answer sentences from accepted claims]
    Writer --> Cite[Citation check<br/>deterministic, removes unsupported sentences]
    Cite --> Answer([Answer with citations, status, cost and trace])

    LLM[LLM gateway<br/>LiteLLM, budgets, record and replay] -.-> Intake
    LLM -.-> Reader
    LLM -.-> Verifier
    LLM -.-> Writer
```

### Agents and their outputs

| Agent | Owns | Model calls | Does not |
|---|---|---|---|
| Orchestrator | Routing, budgets, stop, pause for review | None (deterministic graph code) | Search, read, judge, write |
| Scout | Candidate sources, ranked by relevance and reputability | Search APIs only | Read full text, judge |
| Reader | Passages and, for visual sources, chart, table and diagram readings | Yes | Judge support, write |
| Verifier | Relationship label (supports, contradicts, partial) per claim and evidence | Yes | Search, write |
| Writer | Candidate claims and answer sentences | Yes | Accept claims, add evidence |
| Citation check | Pass or fail per answer sentence | None (rule) | Repair sentences |

A human reviewer can select evidence or request more search. A reviewer cannot add evidence, change a verifier label or raise an answer's status.

### Code layout

Import rules are enforced by `import-linter` (three contracts, run by `just lint`).

| Package | Responsibility |
|---|---|
| `domain` | Schemas and pure rules. Imports nothing else in the application |
| `llm` | Gateway to hosted model APIs, budgets, record and replay. The only package that imports LiteLLM |
| `sources` | Source descriptors and a registry that enables a source only when its key is present |
| `ingestion` | Fetch, snapshot, parse, chunk, span, embed and index |
| `retrieval` | Keyword and dense search, fusion, reranking, provider adapters |
| `verification` | Relationship checks, quote check, credibility, citation check |
| `agents` | Agent roles: Scout, Reader, Writer and their tools |
| `orchestration` | LangGraph investigation. The only package that imports LangGraph |
| `storage` | Postgres schemas, job table, repositories |
| `worker` | Queue worker for `RUN_MODE=queue` |
| `api` | FastAPI routes, auth, rate limits, export, replay |
| `web` | Built chat frontend (source in `frontend/`, React and Vite) |
| `evaluation` | Dataset adapters, baselines, metrics, reports |

## Features

- **Evidence first.** Answer sentences are built from claims that the verifier marked as supported. Unsupported sentences are removed before the answer is shown.
- **Multimodal sources.** Uploads and web sources are parsed to passages with spans. Tables keep cell structure. PDF pages keep their images and boxes.
- **Honest status.** Each answer has one of: Strong, Limited, Contradictory, Outdated, Unreliable, Insufficient, None. A rule sets it from the evidence.
- **Conflicts kept.** When sources disagree, both sides stay in the answer, with the difference stated.
- **Human review on request.** A run can pause at fixed decision points (see the `review` endpoints).
- **Trace and cost.** Every agent step, skipped source and model call is recorded with its cost. Each question has a spend cap.
- **Replay.** A read-only mode serves recorded investigations with no keys, no model calls and no database.

## Quick start

### Requirements

| Tool | Version | Used for |
|---|---|---|
| Git | any recent | Clone |
| Docker with Compose | v2 | Postgres with pgvector |
| [uv](https://docs.astral.sh/uv/) | 0.13 or later | Python 3.14 environment and dependencies |
| [just](https://just.systems/) | any recent | Task runner (commands below) |
| Node.js | 22 (see `frontend/.nvmrc`) | Frontend build |

### 1. Install

```bash
git clone https://github.com/ajaydsudhir/substantiate.git
cd substantiate
uv sync                    # app and dev dependencies
uv sync --group ml         # add for live questions: embedder, reranker, Docling parsers
```

### 2. Configure

```bash
cp .env.example .env
python -c "import secrets; print(secrets.token_urlsafe(32))"   # use the output as API_KEYS
```

Edit `.env`:

- `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB` and `DATABASE_URL` must agree with each other. Compose refuses to start without the `POSTGRES_*` values.
- `API_KEYS`: the generated value. The API refuses to start without it.
- Provider keys: see [Keys and sources](#keys-and-sources). Only needed for live questions.

Never commit `.env`. It is git-ignored, and a pre-commit hook scans for secrets.

### 3. Start the database and the API

```bash
just up                    # Postgres with pgvector, on 127.0.0.1:5432
just migrate               # apply database migrations
just api                   # builds the frontend, then serves http://127.0.0.1:8000/app/
```

### 4. Ask a question

1. Open `http://127.0.0.1:8000/app/`.
2. Enter the `API_KEYS` value under **Access key**.
3. Under **Settings → Provider keys**, enter the base keys if they are not in `.env`.
4. Ask a question. Progress streams in the chat.
5. Click a citation number after a claim to open its evidence.

### Try it without keys

```bash
just replay                # http://127.0.0.1:8001/app/  (no database, no model calls)
```

Replay serves one recorded investigation. Its only question is:

> Do dense retrievers beat BM25 zero-shot on new, out-of-domain retrieval datasets without tuning?

Expected result: status `answered`, answer status `outdated`, confidence `medium`, spend about USD 0.002. The answer is in the chat UI, with its evidence.

### Run a worker (optional)

For long runs, the API can hand questions to a queue worker instead of running them in-process:

```bash
# .env: RUN_MODE=queue
just api                   # terminal 1
just worker                # terminal 2; start more copies to scale
```

## Keys and sources

Full instructions for each key: **[docs/api-keys.md](docs/api-keys.md)**.

| Kind | Keys | Behaviour |
|---|---|---|
| Keyless | None | Always on. For example arXiv, OpenAlex, PubMed, SEC EDGAR, World Bank |
| Base | `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, `GEMINI_API_KEY`, `TAVILY_API_KEY` | Required for a live question. The error names any missing variable and no run starts |
| Add-on | One per domain, for example `FRED_API_KEY`, `COURTLISTENER_TOKEN`, `CENSUS_API_KEY` | Optional. Unlocks that domain's sources. Without it, the sources are skipped and the trace says so |

Domains with add-on sources: finance, healthcare, law, government statistics, environment, sports, patents, datasets, code, scholarly and web.

Keys entered in the browser are sent with each run, kept in the browser session, and never stored, logged or exported by the server. **Settings → Key status** shows names and on/off only.

## Configuration

Set in `.env`. Defaults are in `src/substantiate/settings.py`.

| Setting | Default | Meaning |
|---|---|---|
| `API_KEYS` | (required) | Comma-separated access keys. Production refuses to start without one |
| `INVESTIGATION_COST_CAP_USD` | `0.50` | One question stops at this spend |
| `DAILY_COST_CAP_USD` | `5.00` | New questions get `429` once the UTC day reaches this total |
| `KILL_SWITCH` | `false` | `true` refuses new questions with `503` |
| `RATE_LIMIT_PER_MINUTE` | `60` | Requests per key per minute. Counted per API process |
| `RUN_MODE` | `inprocess` | `queue` hands questions to `just worker` processes |
| `RERANKER_ENABLED` | `true` | `false` saves about 1.7 GB RAM |
| `MAX_UPLOAD_BYTES` | 25 MiB | Upload size limit |
| `HEALTH_RECORDS_ENABLED` | `false` | Health-record parsing stays off until the owner approves the sensitive-data policy |
| `API_DOCS` | `false` | Interactive API docs and OpenAPI schema. Off when keys are set |

Measured memory on a CPU-only Linux host:

| Mode | Peak RAM |
|---|---|
| `just replay` | about 0.45 GB |
| `just api`, first live question | about 4.0 GB |
| `just api` with `RERANKER_ENABLED=false` | about 2.3 GB |

Docling PDF ingestion is the heaviest path and is not yet measured. Close other large applications before a live question.

## API

All routes are under `/v1`. The schema is in [docs/openapi.json](docs/openapi.json). A test fails when it is stale.

Every route except `GET /v1/health` needs the `X-API-Key` header when `API_KEYS` is set. Session and investigation routes also need `X-Session-ID`.

| Method | Path | Purpose |
|---|---|---|
| GET | `/v1/health` | Liveness |
| GET | `/v1/sources/status` | Which sources are enabled by the keys present |
| POST | `/v1/sessions` | Create a session |
| GET | `/v1/sessions/{session_id}` | Read a session |
| DELETE | `/v1/sessions/{session_id}` | Close a session and purge its investigations and uploads |
| POST | `/v1/uploads` | Upload a file to the session (`X-Filename` header, raw body) |
| GET | `/v1/uploads/{sha256}/document` | Stored PDF of an upload |
| POST | `/v1/sessions/{session_id}/ask` | Start an investigation (body: `{"query": "..."}`) |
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

Example (replay mode, no key):

```bash
SID=$(curl -s -X POST http://127.0.0.1:8001/v1/sessions | python -c 'import sys,json;print(json.load(sys.stdin)["id"])')
curl -s -X POST http://127.0.0.1:8001/v1/sessions/$SID/ask -H 'content-type: application/json' \
  -d '{"query":"Do dense retrievers beat BM25 zero-shot on new, out-of-domain retrieval datasets without tuning?"}'
```

Poll `GET /v1/investigations/{id}` with the `X-Session-ID` header until `status` is `answered`.

## Verify the install

With `just api` running (keys set):

| Check | Command | Expected |
|---|---|---|
| Liveness | `curl -s http://127.0.0.1:8000/v1/health` | `{"status":"ok"}` |
| Auth gate | `curl -s -o /dev/null -w '%{http_code}' -X POST http://127.0.0.1:8000/v1/sessions` | `401` |
| Missing base key | Ask a question with no provider key | `422`; the detail names the variable; no run starts |
| Smoke tests | `SMOKE_BASE_URL=http://127.0.0.1:8000 uv run pytest tests/smoke -m smoke` | 4 passed, 1 skipped |

With `just replay` running, the replay check above should return `answered`, `outdated` and `medium`.

## Results

Dev subsets, single seed. Full tables and intervals are in the project's evaluation records. The numbers below are from those records and reflect the current code.

| Experiment | Result | Reading |
|---|---|---|
| ViDoRe V3 finance, 100 questions: hybrid RAG (B2) vs hybrid with verification (B3) | Accuracy 0.36 (0.27 to 0.45) vs 0.27 (0.18 to 0.36) | Verification lowers accuracy here, because B3 abstains on 28 questions. Its citation precision is higher: 0.60 vs 0.34 |
| SciFact dev, 20 claims: evidence-first vs closed-book (B0) | Answer rate 0.90 vs 0.95; citation pass 1.00 | Citation pass means each sentence has a verifier-supported citation. It is not a span-level quote check (see Limitations) |
| HotpotQA, 20 questions (out of domain) | Answer F1 0.046 vs 0.095 for B0 | Negative result. The cause is not yet checked |
| Gap set, 30 items, freshness rule on | Status agreement with gold 0.00 | Negative result. The rule moves answers to `outdated`, which the gold labels do not |
| Cost | About USD 0.002 to 0.007 per question | Evidence-first answers, measured on the dev runs |

To reproduce the SciFact comparison (needs `OPENAI_API_KEY` and `ANTHROPIC_API_KEY`; about USD 0.06 at the default sizes):

```bash
just data scifact
uv run python -m substantiate.evaluation.evidence_first --dataset scifact --cap-usd 0.10 --out data/runs/reproduce-scifact
```

The run stops at the cap; run the same command to resume. Read `data/runs/reproduce-scifact/summary.json`. Model outputs vary, so expect rates to move by a question or two out of 20.

## Development

```bash
uv run pre-commit install  # once per clone: file checks, ruff, ty, gitleaks before each commit
just lint                  # ruff check, ruff format, import contracts
just typecheck             # ty
just test                  # builds the frontend, then runs pytest (no smoke tests)
just openapi               # regenerate docs/openapi.json after an API change
```

Database tests need a database that can be reset. The test fixture drops and recreates the `persistent` and `session` schemas in it. Never point it at a development database.

```bash
docker compose exec postgres psql -U <USER> -d postgres -c "CREATE DATABASE substantiate_test;"
SUBSTANTIATE_TEST_DATABASE_URL=postgresql://<USER>:<PASSWORD>@127.0.0.1:5432/substantiate_test just test
```

Tests that need the `ml` group skip with `needs the ml dependency group`. Default tests never call live providers. Live tests cost money and run with `uv run pytest -m live`.

Frontend:

```bash
cd frontend
npm ci
npm run lint && npm run typecheck && npm test
npm run build && npm run budget      # bundle budget: 250 KB gzip, initial JavaScript
```

End-to-end and visual tests run in the Playwright image that CI uses. They need the replay API on port 8011:

```bash
(cd frontend && npm run build) && uv run uvicorn substantiate.api.composition:replay_app --factory --host 127.0.0.1 --port 8011 &
docker run --rm --network host -v "$PWD":/work -w /work/frontend \
  mcr.microsoft.com/playwright:v1.66.1-noble \
  bash -lc 'npm ci && npx playwright test --project=chromium'
pkill -f 'port 8011'       # stop the background replay server
```

CI (`.github/workflows/ci.yml`) runs on every push and pull request: frontend checks, end-to-end and visual tests, lint, types, import rules, database tests, smoke tests, supply-chain audit, licence policy and secret scanning over the full history.

## Self-hosting

The self-hosted stack runs Postgres, the API, workers and Caddy. Caddy is the only public entry point and serves HTTPS.

1. In `.env`, set the keys you use, `API_KEYS`, and optionally `DEMO_DOMAIN` (a domain whose DNS points at the host). Without `DEMO_DOMAIN`, Caddy serves `localhost` with an internal certificate and browsers show a warning.
2. Start:

   ```bash
   docker compose -f compose.prod.yaml up -d --build
   docker compose -f compose.prod.yaml ps
   ```

3. Open `https://localhost/app/` (or `https://<DEMO_DOMAIN>/app/`).

- Only Caddy publishes ports 80 and 443. A public domain needs both open for certificates.
- The API container refuses to start without `API_KEYS`.
- Scale workers: `docker compose -f compose.prod.yaml up -d --scale worker=4`.
- Change a setting: edit `.env`, then `docker compose -f compose.prod.yaml up -d app worker`.
- Stop with `down`; data is kept. **Irreversible:** `down -v` deletes the database, sessions, uploads and page images.
- Update: `git pull`, then `docker compose -f compose.prod.yaml up -d --build`. Migrations run at start.

## Security

- Secrets stay in `.env` (git-ignored). A gitleaks hook and a CI job block committed secrets.
- API keys are compared in constant time. Failed key checks are throttled per client address.
- Uploads and fetched pages are untrusted. Uploads are encrypted at rest (`SUBSTANTIATE_DATA_KEY`), scoped to their session, and removed when the session closes. Fetched pages pass address and denylist checks, robots rules and size limits.
- Model inputs treat external content as data, not instructions. The test suite includes an injection suite (`tests/security/`).
- Threat model: [docs/threat-model.md](docs/threat-model.md). Reporting: [SECURITY.md](SECURITY.md).

## Limitations

Read these before relying on an answer.

- **Quote check is not on the answer path yet.** The code that checks a quote against its span exists (`verification/quote.py`, used by the text Reader), but the answer path does not call it. Support is the verifier model's verdict on a whole passage. The citation check verifies that a cited verdict exists. It does not verify the quote text against the span. Closing this gap is planned work.
- **Source tiers do not change ranking yet.** Tiers (primary, secondary, tertiary) are used in conflict and acceptance logic. The tier weight in the reranker is not connected in the running app, so ranking is by relevance.
- **Uploads parsed to passages:** PDF, plain text, CSV, XLSX, structured data (JSON, YAML, XML), code, email and Office documents. **Images, audio and video are stored but not parsed**, so they add no evidence. Audio and video are not transcribed on upload.
- **Answers are only as complete as their evidence.** Thin retrieval gives qualified answers or abstentions, not invented claims.
- **Live sources change.** A recorded investigation replays exactly. The live web does not.
- **Evaluation is small.** Results come from dev subsets (20 to 100 items), one seed, mostly one domain. HotpotQA is out of domain.
- **Costs can be under-recorded** when a paid call returns no reply. Recorded spend is a floor.
- **Review is blocking.** A paused run waits until someone decides.
- **Rate limits and the failed-key throttle are per API process.** Several API processes each keep their own counts.
- **Replay answers only its recorded question.**
- **No hosted demo yet.** The repository does not deploy a public instance.
- **Sensitive records.** Health-record parsing is off by default and needs an approved sensitive-data policy.

## Related work and licence

PaperQA2, sufficient-context autoraters, SURE-RAG and TechRAG cover parts of this problem. Substantiate does not claim a new algorithm. It tests whether combining these ideas under one inspectable evidence record improves verifiable answers, and at what cost.

Code is MIT ([LICENSE](LICENSE)). The CI licence check fails on GPL or AGPL shipped dependencies. Datasets and some provider data carry their own terms; see [docs/api-keys.md](docs/api-keys.md) and the source notes in [spikes/README.md](spikes/README.md).
