# Substantiate

[![CI](https://github.com/ajaydsudhir/substantiate/actions/workflows/ci.yml/badge.svg)](https://github.com/ajaydsudhir/substantiate/actions/workflows/ci.yml)

Evidence-first, multimodal, agentic question answering. Substantiate finds sources, reads the exact passages that matter, and writes claims only from evidence it has checked. Each claim links to the span it rests on. The span opens in its native form: a PDF page, a table cell, an image region, a code line, a financial fact.

**Status:** `v0.1.0` released. `v1.0.0` in progress.

## Contents

- [Features](#features)
- [Quick start](#quick-start)
- [Keys and sources](#keys-and-sources)
- [Configuration and limits](#configuration-and-limits)
- [Verify the install](#verify-the-install)
- [Reproduce an experiment](#reproduce-an-experiment)
- [Self-hosting](#self-hosting)
- [API](#api)
- [Architecture](#architecture)
- [Development](#development)
- [Limitations](#limitations)
- [Security, licence, roadmap](#security-licence-roadmap)

## Features

- **Evidence first.** Claims come from verified quotes. A sentence without a verified span is removed before the answer is shown.
- **Any source.** Uploads (documents, spreadsheets, structured data, code, images, audio) and sources on the web and in domain databases, grouped by domain.
- **Reads, does not skim.** Sources are read in full and cut to exact spans; abstracts and snippets are not evidence on their own.
- **Ranked by trust.** Sources are tiered by reputability (primary, secondary, tertiary) and ranked by relevance. Conflicts keep both sides and state the difference.
- **Honest status.** Answers are labelled Strong, Limited, Contradictory, Outdated, Unreliable, Insufficient or None. A rule sets the status; no person can raise it.
- **Human review on request.** A run pauses at fixed decision points. A reviewer can select evidence or request more search. A reviewer cannot add evidence or change a label.
- **Trace and cost.** Every agent step, skipped source and model call is in the trace, with cost and budget use.


## Quick start

Requirements: Git, Docker with Compose, [uv](https://docs.astral.sh/uv/), [just](https://just.systems/), Node.js 22.

```bash
git clone https://github.com/ajaydsudhir/substantiate.git
cd substantiate
uv sync                    # app and dev groups
uv sync --group ml         # live questions: embedder, reranker, Docling parsers
cp .env.example .env       # then fill keys (see Keys and sources)
just up                    # Postgres with pgvector, in Docker
just migrate
just api                   # http://127.0.0.1:8000/app/
```

Set `API_KEYS` in `.env` before starting. Generate one:

```bash
python -c "import secrets; print(secrets.token_urlsafe(32))"
```

Open `http://127.0.0.1:8000/app/`, enter that value under **Access key**, ask a question. Click the number after a claim to open its evidence.

### Try it without keys

```bash
just replay                # http://127.0.0.1:8001/app/
```

Replay serves recorded investigations. It makes no model or search calls and needs no database. Recorded question: *Do dense retrievers beat BM25 zero-shot on new, out-of-domain retrieval datasets without tuning?*

## Keys and sources

Substantiate uses three kinds of access. Full instructions for getting each key: **[docs/api-keys.md](docs/api-keys.md)**.

| Kind | Keys | Behaviour |
|---|---|---|
| **Keyless** | None | Always on. Free sources such as arXiv, OpenAlex, PubMed, SEC EDGAR, World Bank |
| **Base** | `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, `GEMINI_API_KEY`, `TAVILY_API_KEY` | Required. A live question does not start without them; the error names the missing variable |
| **Add-on** | One key per domain, for example `FRED_API_KEY`, `COURTLISTENER_TOKEN`, `CENSUS_API_KEY` | Optional. Unlocks that domain's sources. Without it, the sources are skipped and the trace says so |

Domains with add-on keys: finance, healthcare, law, government statistics, environment, sports, patents, datasets, code (rate limits), scholarly (rate limits and full text), web (alternatives). The full list is in `docs/api-keys.md`.

Keys can also be entered in the frontend under **Settings → Provider keys**. They are sent with each run, stay in the browser session, and are never stored, logged or exported by the server. **Settings → Key status** shows which base keys are set (in the tab or on the server) and which add-on sources are on. It shows names and on/off only, never values.

## Configuration and limits

Set in `.env` (defaults in `src/substantiate/settings.py`):

| Setting | Default | Meaning |
|---|---|---|
| `INVESTIGATION_COST_CAP_USD` | 0.50 | One question stops at this spend |
| `DAILY_COST_CAP_USD` | 5.00 | New questions get `429` once the UTC day reaches this |
| `KILL_SWITCH` | `false` | `true` refuses every new question with `503` |
| `RATE_LIMIT_PER_MINUTE` | 60 | Requests per key per minute |
| `RERANKER_ENABLED` | `true` | `false` saves about 1.7 GB RAM |

Memory, measured on Linux, CPU only:

| Mode | Peak RAM |
|---|---|
| `just replay` | about 0.45 GB |
| `just api`, first live question | about 4.0 GB |
| `just api` with `RERANKER_ENABLED=false` | about 2.3 GB |

Docling PDF ingestion is the heaviest path and is not yet measured. Close other large applications before a live question.

## Verify the install

With `just api` running:

| Check | Command | Expected |
|---|---|---|
| Liveness | `curl -s http://127.0.0.1:8000/v1/health` | `{"status":"ok"}` |
| Auth gate | `curl -s -o /dev/null -w '%{http_code}' -X POST http://127.0.0.1:8000/v1/sessions` | `401` |
| Missing base key | Ask a question with no provider key | `422`; the detail names the missing variable; no run starts |
| Smoke tests | `SMOKE_BASE_URL=http://127.0.0.1:8000 uv run pytest tests/smoke -m smoke` | 4 passed, 1 skipped |

With `just replay` running, create a session and ask the recorded question. Expected: `answered`, status `outdated`, confidence `medium`.

Automated checks:

```bash
just lint                  # ruff, format, import contracts
just typecheck             # ty
SUBSTANTIATE_TEST_DATABASE_URL=postgresql://<USER>:<PASSWORD>@127.0.0.1:5432/substantiate_test just test
```

Create `substantiate_test` first: `docker compose exec postgres psql -U <USER> -d postgres -c "CREATE DATABASE substantiate_test;"`. The test fixture drops and recreates the `persistent` and `session` schemas there. Never point it at a development database.

Frontend:

```bash
cd frontend && npm ci && npm run lint && npm run typecheck && npm test && npm run build && npm run budget
```

End-to-end and visual tests run in the Playwright image used by CI. They need the replay API on port 8011:

```bash
(cd frontend && npm run build) && uv run uvicorn substantiate.api.composition:replay_app --factory --host 127.0.0.1 --port 8011 &
docker run --rm --network host -v "$PWD":/work -w /work/frontend \
  mcr.microsoft.com/playwright:v1.66.1-noble \
  bash -lc 'npm ci && npx playwright test --project=chromium'
```

Stop the background server afterwards. Default tests never call live providers. Live tests cost money and run with `uv run pytest -m live`.

## Reproduce an experiment

The SciFact check compares evidence-first answers with a closed-book baseline (B0) on 20 dev claims. It needs `OPENAI_API_KEY` and `ANTHROPIC_API_KEY` and costs about USD 0.06.

```bash
just data scifact
uv run python -m substantiate.evaluation.evidence_first --dataset scifact --cap-usd 0.10 --out data/runs/reproduce-scifact
```

The run stops at the cap; run the same command to resume. Read `data/runs/reproduce-scifact/summary.json`. Model outputs vary; expect rates to move by a question or two out of 20.

The ViDoRe and knowledge-base stores come from `uv run --group ml python -m substantiate.ingestion.job --dataset vidore-finance` (after `just up` and `just migrate`).

Benchmark results and their intervals are summarised in the Results table above; full reports are kept with the project's evaluation records.

## Self-hosting

The self-hosted stack runs Postgres, the API, the worker and Caddy as the only public entry point.

1. Create `.env` with the keys you use. Optionally set `DEMO_DOMAIN` to a domain whose DNS points at the host. Without it, Caddy serves `localhost` with an internal certificate and browsers warn.
2. Start:

   ```bash
   docker compose -f compose.prod.yaml up -d --build
   docker compose -f compose.prod.yaml ps
   ```

3. Open `https://localhost/app/` (or `https://<DEMO_DOMAIN>/app/`).

- Only Caddy publishes ports 80 and 443. A public domain needs both open for certificates.
- Interactive API docs and `/openapi.json` are off (`API_DOCS=false`).
- Scale workers: `docker compose -f compose.prod.yaml up -d --scale worker=4`.
- Change a setting: edit `.env`, then `docker compose -f compose.prod.yaml up -d app worker`.
- Stop with `down` (keeps data). **Irreversible:** `down -v` deletes the database, sessions, uploads and page images.
- Update: `git pull`, then `docker compose -f compose.prod.yaml up -d --build`. Migrations run at start.

## API

All routes are under `/v1`. Schema: [docs/openapi.json](docs/openapi.json); a test fails when it is stale. Every route except `GET /v1/health` needs `X-API-Key` when `API_KEYS` is set. Investigation routes also need `X-Session-ID`.

| Method | Path | Purpose |
|---|---|---|
| GET | `/v1/health` | Liveness |
| POST | `/v1/sessions` | Create a session |
| DELETE | `/v1/sessions/{session_id}` | Close a session and purge its data |
| POST | `/v1/uploads` | Upload a file to a session (planned, plan phase 2) |
| POST | `/v1/sessions/{session_id}/ask` | Start an investigation |
| GET | `/v1/investigations/{id}` | Status, answer, claims, status, confidence, spend |
| GET | `/v1/investigations/{id}/events` | Server-sent progress events |
| GET | `/v1/investigations/{id}/review` | Decision a paused run waits for |
| POST | `/v1/investigations/{id}/decisions` | Send decisions and resume |
| POST | `/v1/investigations/{id}/cancel` | Stop a run (planned, plan phase 6) |
| GET | `/v1/investigations/{id}/claims` | Claims with status and evidence |
| GET | `/v1/investigations/{id}/trace` | Trace events: agent, stage, decision, cost |
| GET | `/v1/investigations/{id}/export` | Investigation record |
| GET | `/v1/evidence/{id}` | Evidence with span and source |
| GET | `/v1/evidence/{id}/image` | Page image or figure crop |

## Architecture

Five LLM agents and one deterministic checker, each owning one output:

| Agent | Owns |
|---|---|
| Orchestrator | Decisions: dispatch, stop, pause for review |
| Scout | Candidate sources, ranked by relevance and reputability |
| Reader | Exact quotes with spans |
| Verifier | Relationship label for each claim and quote |
| Writer | Candidate claims and answer sentences |
| Citation check | Pass or fail per sentence (deterministic) |

A deterministic Acquirer fetches, snapshots, parses and indexes sources. A deterministic quote check rejects any quote not found in its span.

Modules (import rules enforced by import-linter):

| Module | Responsibility |
|---|---|
| `domain` | Schemas and pure rules; imports nothing else |
| `llm` | Gateway to hosted model APIs; budgets; record and replay. Only module that imports LiteLLM |
| `sources` | Source descriptors and the key-based registry |
| `ingestion` | Fetch, snapshot, parse, chunk, span, embed, index |
| `retrieval` | Keyword, dense, fusion, reranking, providers |
| `verification` | Quote check, relationships, reputability, citation check |
| `agents` | Agent prompts, tools and bounds |
| `orchestration` | LangGraph investigation. Only module that imports LangGraph |
| `storage` | Postgres schemas `persistent` and `session`, job table |
| `api` | FastAPI routes, auth, rate limits, export, replay |
| `web` | Chat frontend (`frontend/`, React and Vite) |
| `evaluation` | Dataset adapters, runners, metrics |

## Development

```bash
uv run pre-commit install  # once per clone: file checks, ruff, ty, gitleaks before each commit
just test                  # pytest
just openapi               # regenerate docs/openapi.json after an API change
```

Tests that need the `ml` group skip with `needs the ml dependency group`.

CI (`.github/workflows/ci.yml`) runs on every push and pull request: frontend checks, end-to-end and visual tests, quality (lint, types, import rules, database tests, smoke), supply-chain audit and licence policy, and secret scanning over the full history.

## Limitations

- An answer is only as complete as its evidence. Thin retrieval gives qualified answers or abstentions, not invented claims.
- Citation and numeric checks are automatic. No person reviews them.
- Live sources change. A recorded investigation replays exactly; the live web does not.
- Results come from dev subsets and one seed. HotpotQA is out of domain.
- Costs can be under-recorded when a paid call returns no reply. Recorded spend is a floor.
- A run waits at each review point until someone decides, so it can be slow.
- Provider keys sent in a request must travel over HTTPS. The API does not refuse plain HTTP; the self-hosted stack serves HTTPS.
- Rate limits, the failed-key throttle and the daily cap hold within one API process until the worker queue lands (plan phase 6).
- Medical and other sensitive records are handled only under a written sensitive-data policy, and only after the owner approves it.

## Security, licence, roadmap

- Credentials stay in `.env` (git-ignored). A gitleaks hook and CI job block committed secrets.
- API keys are compared in constant time. Failed key checks are throttled per client address.
- Fetched pages and uploads are untrusted: address and denylist rules, robots rules, size limits, and content reaches models as data through guards.
- Threat model: [docs/threat-model.md](docs/threat-model.md). Reporting: [SECURITY.md](SECURITY.md).
- Code is MIT ([LICENSE](LICENSE)). The CI licence check fails on GPL or AGPL shipped dependencies. Datasets and some provider data carry their own terms; see [docs/api-keys.md](docs/api-keys.md) and the source notes in [spikes/README.md](spikes/README.md).

## Related work

PaperQA2, sufficient-context autoraters, SURE-RAG and TechRAG cover parts of this problem. Substantiate claims no new algorithm; it tests whether combining them under one inspectable evidence record improves verifiable answers, and at what cost.

## Licence

MIT. See [LICENSE](LICENSE).
