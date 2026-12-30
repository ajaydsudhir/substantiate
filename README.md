# Substantiate

[![CI](https://github.com/ajaydsudhir/substantiate/actions/workflows/ci.yml/badge.svg)](https://github.com/ajaydsudhir/substantiate/actions/workflows/ci.yml)

An evidence-centric, multimodal, agentic RAG system for technical questions. It answers only after it has found and checked the evidence. Each sentence of the answer links to the claim and the source passage it rests on. When the evidence is weak, outdated, contradictory or missing, the answer says so.

Status: `v0.1.0` is the first checkpoint: the whole pipeline runs through the API and the chat frontend, with baseline results. `v1.0.0` is in progress. The remaining evaluation, the self-hosted stack, the review panel and the known limitations are done. The public replay demo and the technical report are not done, and the release is not tagged yet. See [Roadmap](#roadmap).

## Contents

- [How it works](#how-it-works)
- [Quick start](#quick-start)
- [Self-hosting](#self-hosting)
- [Reproduce an experiment](#reproduce-an-experiment)
- [Results](#results)
- [API](#api)
- [Architecture](#architecture)
- [Decisions](#decisions)
- [Development](#development)
- [Known limitations](#known-limitations)
- [Security](#security)
- [Licences](#licences)
- [Roadmap](#roadmap)
- [Related work](#related-work)

## How it works

Conventional RAG retrieves passages and writes a fluent answer, without checking that the passages support it. This system treats that check as the main task. It does not answer from the model's memory. For each question it:

1. Interprets the query and decomposes it into investigation questions with their evidence requirements. No answer text is written here (ADR 0017).
2. Checks the knowledge base for stored passages that answer each question.
3. Searches the web and scholarly sources for what the knowledge base lacks, and ingests the HTML pages it can read. For visual questions it also reads the images a web image search returns. A PDF found on the web is not read at run time, so it is reported as a gap (see Known limitations).
4. Verifies each claim-evidence pair for relationship (supports, contradicts, partially supports, contextualizes, does not address, insufficient information), source tier and date.
5. Extracts candidate claims from the retrieved passages. A candidate is accepted only when its cited passage supports it. A candidate that another retrieved passage contradicts is kept as a contradicted claim.
6. Applies a rule-based sufficiency check. Missing or outdated evidence leads to another search. Conflicting evidence leads to a bounded investigation.
7. Pauses at fixed decision points (conflicting evidence, or insufficient evidence with budget left) for a person, who may choose evidence, ask for more search or confirm sufficiency (ADR 0018). A person cannot add evidence the system did not find, change a verifier label or raise the answer status.
8. Drafts the answer from accepted claims only. A sentence that cites no accepted claim is removed.
9. Shows each sentence with links to its claim and evidence, and states what could not be established.

Three bounded worker agents search: a web worker (Tavily, fetch), a scholarly and code worker (arXiv, Semantic Scholar, OpenAlex, Crossref, GitHub) and a multimodal worker that reads tables and figures, called only when a claim needs that kind of evidence. An orchestrator runs the investigation on LangGraph. The schemas and decision rules live in a framework-independent package.

```mermaid
flowchart TD
    q["User question"] --> int["Interpret and decompose<br/>into questions, no answer text"]
    int --> kb["Knowledge base<br/>stored passages checked first"]
    kb --> plan["Plan: dispatch questions"]
    plan --> web["Web worker<br/>Tavily, fetch, ingest"]
    plan --> sch["Scholarly and code worker<br/>arXiv, OpenAlex, GitHub"]
    plan --> mm["Multimodal worker<br/>tables and figures, when needed"]
    web --> ver["Verify each claim-evidence pair<br/>relationship, source tier, date"]
    sch --> ver
    mm --> ver
    ver --> ext["Extract candidate claims<br/>from retrieved passages only"]
    ext --> suff{"Sufficiency rule"}
    suff -->|"gaps, budget left"| plan
    suff -->|"conflict"| inv["Investigate: bounded search"]
    suff -->|"outdated"| ref["Refresh: newer sources"]
    inv --> ver
    ref --> ver
    suff -->|"decision point"| rev["Human review: run paused<br/>until a person decides"]
    suff -->|"sufficient, or limits reached"| draft["Draft answer from accepted claims"]
    draft --> out["Answer: every sentence links to its evidence,<br/>or says what could not be established"]
```

**Answer states.** The answer status is one of these. The system reports no invented confidence score. The confidence shown with the status comes from a documented rule over verified counts, independent sources, contradictions and gaps.

| Evidence state | Response |
|---|---|
| Strong | A supported conclusion |
| Limited | A qualified conclusion |
| Contradictory | The competing findings and why they differ |
| Outdated | The age of the evidence, plus a search for newer sources |
| Unreliable | The reliability concerns |
| Insufficient | What cannot be established |
| None | A statement that no reliable answer can be given |

**Evidence.** Evidence is stored at the smallest traceable unit: a passage, a table with its context, a figure with its caption, or a page region with a box. Stored ViDoRe documents have page regions and boxes. Web pages have passages and tables. Web images are stored whole, without a box. Each source records its type, origin, publisher, date, version, lineage and a credibility tier with a stated rationale. Credibility is assessed separately from evidence quality. Each answer comes with an inspectable record of its claims, evidence, relationships and trace.

## Quick start

Requirements: Docker with Compose, `uv` (it installs Python 3.14), and `just`.

```bash
git clone <repository-url> substantiate && cd substantiate
uv sync                       # app and dev dependency groups
cp .env.example .env          # set POSTGRES_* and API_KEYS (see Keys below)
just up                       # Postgres with pgvector and the mlflow database
just migrate                  # apply database migrations
just api                      # API and chat frontend on http://127.0.0.1:8000/app/
```

Open `http://127.0.0.1:8000/app/`:

1. Enter your `API_KEYS` value in **Access key**.
2. Type a question and press **Send**. The answer shows its status, the claims, a trace and the cost. **Low-cost mode** uses the cheap model only, with lower limits.
3. Click a claim marker (the number after a sentence) to open its source passage. Tables and figures open the page image.

A run that needs a missing provider key stops before any model call and names the variable.

**Try it without keys.** The replay mode serves recorded investigations. It makes no model or search calls and needs no database:

```bash
just replay                   # http://127.0.0.1:8001/app/ (recorded questions only)
```

![Answer, claims and trace, with the status bar and cost](assets/screenshots/replay-answer.png)

![Evidence view with the source page image](assets/screenshots/replay-evidence.png)

### Keys and spending

You pay providers with your own keys. Set a monthly spend limit on each account before you add its key.

| Variable | Used for | Needed |
|---|---|---|
| `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB` | Local Postgres | Yes |
| `API_KEYS` | Your access key for the API, at least 32 characters. Generate one with `python -c "import secrets; print(secrets.token_urlsafe(32))"` | Yes |
| `OPENAI_API_KEY` | Cheap tier, and the fallback of the strong tier | Yes, for questions |
| `ANTHROPIC_API_KEY` | Strong tier | Yes, for questions |
| `GEMINI_API_KEY` | Vision tier for tables and figures | Yes, for multimodal questions |
| `TAVILY_API_KEY` | Live web search. Without it, each search reports a gap | Recommended |
| `GITHUB_TOKEN`, `SEMANTIC_SCHOLAR_API_KEY` | Higher rate limits for GitHub and Semantic Scholar | Optional |
| `HF_TOKEN` | Gated benchmark downloads | Only for those datasets |

Keys can also be entered in the chat frontend under **Settings → Provider keys → Save keys**. The status then reads "Saved for this tab": the keys stay in the browser session only. A key sent in a request replaces the one in `.env` for that run only. The server does not store, log, trace or export it. Send keys only over HTTPS.

Spending limits, set in `src/substantiate/settings.py` and overridable in `.env`:

| Setting | Default | Meaning |
|---|---|---|
| `INVESTIGATION_COST_CAP_USD` | 0.50 | One question stops at this spend |
| `DAILY_COST_CAP_USD` | 5.00 | New questions get `429` once the UTC day reaches this |
| `KILL_SWITCH` | `false` | `true` refuses every new question with `503` |
| `RATE_LIMIT_PER_MINUTE` | 60 | Requests per key per minute |

## Self-hosting

This runs the stack on your own machine or server: Postgres, the API with the chat frontend, and Caddy as the only public entry point. It needs Docker with Compose and enough disk for the images and the embedding model, which downloads on the first start. The sizes were not measured.

1. Create `.env` with `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB`, `API_KEYS`, and only the provider keys you use. Do not leave a key variable empty. Optionally set `DEMO_DOMAIN` to a domain whose DNS points at the machine. Without it, Caddy serves `localhost` with its internal certificate, and browsers warn.
2. Start the stack. Always pass the production file, because the default file is for development:

   ```bash
   docker compose -f compose.prod.yaml up -d --build
   docker compose -f compose.prod.yaml ps
   ```

3. Open `https://localhost/app/` (or `https://<DEMO_DOMAIN>/app/`). `GET /v1/health` returns `{"status":"ok"}` without a key.

Only Caddy publishes ports 80 and 443. For a public domain, ports 80 and 443 must be open to the internet, so that Caddy can get its certificate.

- Every data route needs `X-API-Key`. A wrong key returns `401`. Ten failed checks per client address per minute are blocked.
- The interactive docs and `/openapi.json` are off in this stack (`API_DOCS` is false).
- To change a setting, edit `.env` and run `docker compose -f compose.prod.yaml up -d app`.
- Stop the stack with `docker compose -f compose.prod.yaml down`. This keeps the data.
- **Irreversible:** `docker compose -f compose.prod.yaml down -v` also deletes the database, the sessions and the page images.
- Update with `git pull` and `docker compose -f compose.prod.yaml up -d --build`. Migrations run at start.

## Reproduce an experiment

This reproduces the SciFact check: the evidence-first pipeline and the closed-book baseline B0 on 20 SciFact dev claims. It needs `OPENAI_API_KEY` and `ANTHROPIC_API_KEY` in `.env`, and costs about USD 0.06 at the models listed below.

1. Download the data. Files already present are skipped:

   ```bash
   just data scifact
   ```

2. Run the experiment with a spend cap. This experiment reads SciFact directly and builds its corpus in memory, so ingestion is not needed:

   ```bash
   uv run python -m substantiate.evaluation.evidence_first --dataset scifact --cap-usd 0.10 --out data/runs/reproduce-scifact
   ```

   The run stops at the cap. If it is interrupted, run the same command again to resume.

3. Read `data/runs/reproduce-scifact/summary.json`. Model outputs vary between runs, so expect the rates to move by a question or two out of 20. The recorded run and a later reproduction gave evidence-first answer rates of 0.95 and 0.90, with citation pass 1.00 in both.

The ingestion job builds the ViDoRe and knowledge-base stores used by the other experiments: `uv run --group ml python -m substantiate.ingestion.job --dataset vidore-finance`, after `just up` and `just migrate`. It needs the `ml` group (see [Development](#development)).

## Results

Models come from `src/substantiate/llm/tiers.yaml`:

| Role | Model |
|---|---|
| Cheap tier: extraction, routine verification | `openai/gpt-6-luna` |
| Strong tier: drafting, disputed verifications | `anthropic/claude-haiku-5-5`, fallback `openai/gpt-6-luna` |
| Vision tier: tables and figures | `gemini/gemini-3.5-flash-lite` (provisional, see the decisions table) |
| Judge: grading only | `openai/gpt-6-luna` |

| Dataset | Questions | Used for |
|---|---|---|
| ViDoRe V3, finance (dev) | 100 for B0 to B3, 10 for the agent variants B3 to B6 | Retrieval and verification baselines |
| Gap set (30 verified items, AI/ML) | 30 | Evidence-first status and abstention |
| SciFact (dev) | 20 | Grounding (no gold status) |
| HotpotQA | 20 | Out-of-domain check, labelled |

Variants: B0 closed-book, B2 hybrid RAG (BM25, dense, fusion, rerank), B3 hybrid with verification, B4 a single adaptive agent, B5 the orchestrator with workers, B6 B5 with a contradiction investigation. The evidence-first pipeline is compared with B0 on the gap set, SciFact and HotpotQA. Intervals are bootstrap intervals (seed 1).

- **ViDoRe, 100 questions.** Accuracy: B0 0.11 (0.06 to 0.17), B2 0.36 (0.27 to 0.45), B3 0.27 (0.18 to 0.36). B3 minus B2 is −0.09 (−0.15 to −0.03). B3 abstains on 28 questions and has higher citation precision (0.60 against 0.34). Verification lowers accuracy on this set and raises citation precision.
- **ViDoRe, agent variants.** B4 to B6 each stopped after 5 of 10 answers at their per-variant budget. They are not comparable with B3 and are not reported as results.
- **Gap set, 30 items.** Evidence-first answered 28 and abstained on 2. Citation pass 1.00, no unsupported sentences. Status agreement with gold is 0.00 with the freshness rule on. With the rule off, agreement is 0.50 (0.33 to 0.67), below 0.60 for always answering `limited`. The rule-off run is from an earlier step and was not repeated.
- **SciFact, 20 claims.** Evidence-first answer rate 0.90, citation pass 1.00. B0 answer rate 0.95.
- **HotpotQA, 20 questions, out-of-domain.** Answer F1: evidence-first 0.046 (0.03 to 0.07), B0 0.095 (0.06 to 0.13). The closed-book baseline scores higher here. The cause is not checked.

Cost per question: evidence-first about USD 0.002 to 0.007, B3 about USD 0.001, and the agent variants about USD 0.017.

## API

The API lives under `/v1`. The schema is in [docs/openapi.json](docs/openapi.json). CI regenerates it and fails when it is stale. Every route except `GET /v1/health` needs the `X-API-Key` header when `API_KEYS` is set.

| Method | Path | Purpose |
|---|---|---|
| GET | `/v1/health` | Liveness check. No key needed |
| POST | `/v1/sessions` | Create a session |
| DELETE | `/v1/sessions/{session_id}` | Close a session and purge its session data |
| POST | `/v1/sessions/{session_id}/ask` | Ask a question; starts an investigation |
| GET | `/v1/investigations/{investigation_id}` | Status, stage, answer with its sentences and claims, answer status and confidence, spend against the cap |
| GET | `/v1/investigations/{investigation_id}/events` | Server-sent progress events |
| GET | `/v1/investigations/{investigation_id}/review` | The decision a paused run waits for |
| POST | `/v1/investigations/{investigation_id}/decisions` | Send a person's decisions and resume the run |
| GET | `/v1/investigations/{investigation_id}/claims` | Claims with verification status and evidence |
| GET | `/v1/investigations/{investigation_id}/trace` | Trace events: stage, decision and cost for each step |
| GET | `/v1/investigations/{investigation_id}/export` | The investigation record |
| GET | `/v1/evidence/{evidence_id}` | One evidence item with its source |
| GET | `/v1/evidence/{evidence_id}/image` | The page image or figure crop of an evidence item |

The schema does not yet declare the `X-API-Key` security scheme, so generated clients will not send the header automatically.

## Architecture

| Module | Responsibility |
|---|---|
| `domain` | Schemas, enums and pure rules: sufficiency, source independence, tiers, temporal relevance, answer status and budgets. Imports nothing from the other packages |
| `llm` | The model gateway: LiteLLM behind our own `LLMClient`, structured output with validation and retry, per-call cost, budgets, record and replay, tier mapping. Only this package imports LiteLLM |
| `ingestion` | Fetch (with address and denylist rules), parse (Docling), chunk, embed and index |
| `retrieval` | BM25 (bm25s), dense vectors, filters, rank fusion, reranking, and the search providers |
| `verification` | Claim-evidence relationships, source credibility, date checks, extraction of candidate claims |
| `agents` | Worker definitions: prompts, tool sets, bounds. No LangGraph imports |
| `orchestration` | The LangGraph investigation. Only this package imports LangGraph |
| `storage` | Postgres repositories with two schemas: `persistent` (sources, evidence, embeddings) and `session` (investigations, claims, relationships, trace). Closing a session deletes only session rows |
| `api` | FastAPI routes, authentication, rate limits, export, replay |
| `web` | The chat frontend: React, TypeScript and Vite (source in `frontend/`), built into `src/substantiate/web` at build time and served at `/app` |
| `evaluation` | Dataset adapters, runners, metrics, bootstrap intervals, reports |

Import rules are checked in CI with import-linter. Fetched text and model output are untrusted input: model prompts pass through guards (`llm/guards.py`), and the verifier has no web access.

## Decisions

Each decision is recorded with its reasons in an architecture decision record. The records are kept on the author's machine and summarised here.

| Decision | Status | Summary |
|---|---|---|
| Python 3.14 | Accepted | Spikes confirmed PyTorch and the key dependencies work on it |
| LiteLLM behind our own `LLMClient` | Accepted | One call format, per-response cost. Budgets, record and replay, and tiers are our code |
| Local model tier (vLLM) | Accepted, not wired | Kept as an optional Compose profile. Not in the tiers until a bake-off shows it is good enough |
| Retrieval: Qwen3-Embedding-0.6B, bge-reranker-v2-m3, bm25s | Accepted | Chosen by recall and memory on a 6 GB GPU. Keyword search runs in the application, with no Postgres extension |
| PDF parsing: Docling | Accepted | Marker ruled out for the public demo. PyMuPDF and MinerU excluded because of AGPL terms |
| Benchmark labels mapped to supports and contradicts | Accepted | Mappings documented, lossy ones flagged, each dataset reported separately |
| Vision tier: Gemini 3.5 Flash-Lite | Provisional | Replaced Gemini 2.5 Flash-Lite on 2026-12-28, when the old model was retired. The planned accuracy comparison has not run |
| Verifier tiers: cheap `openai/gpt-6-luna`, strong `anthropic/claude-haiku-5-5` | Accepted | Chosen by a rule fixed before the comparison ran |
| Workers as plain graph nodes | Accepted | The orchestrator owns all state |
| Persistent and session schemas, de-duplicate by content hash and lineage | Accepted | Sources counted once per lineage, so copies do not look like corroboration |
| Request tracing with structlog | Accepted | No MLflow or OpenTelemetry tracing in the service. MLflow tracks evaluation runs |
| Licence policy for shipped dependencies | Accepted | No GPL or AGPL package in the shipped image. The check fails if one is added |
| Local and self-hosted use only | Accepted | No paid hosted service. Users run the project with their own keys |
| Evidence-first answers | Accepted and implemented | Claims are written only after retrieval and verification. Closed-book B0 stays as the comparison |
| Human review at fixed decision points | Accepted and implemented | A person decides only at the decision points. A person cannot raise the status or add evidence |
| Read-only replay | Accepted and implemented | Recorded investigations through the same routes and frontend, with no database and no model calls |
| Custom chat frontend (Gradio removed) | Superseded | Plain HTML and JavaScript. Superseded by the frontend row below |
| Frontend: Vite, React and TypeScript, served by the API at `/app/` | Accepted | Supersedes plain HTML and JavaScript. One origin with the API, typed contract, accessible primitives. Plan in `docs/frontend.md` |

## Development

Setup: `uv sync`, then `uv run pre-commit install` once per clone. The hooks run file checks, ruff, ty and secret detection before each commit.

```bash
just lint        # ruff, ruff format check, import contracts
just typecheck   # ty
just test        # pytest
```

The default install does not include the `ml` group (Docling, sentence-transformers, PyTorch). Tests that need it skip with `needs the ml dependency group`. Install it with `uv sync --group ml` when you work on ingestion or the embedding models. The download is large.

**Database tests.** They are skipped unless `SUBSTANTIATE_TEST_DATABASE_URL` is set. Create a separate database in the local Postgres container, using your `POSTGRES_USER`:

```bash
docker compose exec postgres psql -U <POSTGRES_USER> -d postgres -c "CREATE DATABASE substantiate_test;"
export SUBSTANTIATE_TEST_DATABASE_URL=postgresql://<POSTGRES_USER>:<POSTGRES_PASSWORD>@127.0.0.1:5432/substantiate_test
just test
```

**Warning:** the database fixture drops and recreates the `persistent` and `session` schemas in that database. It refuses any name without `test`, but never point the variable at your development database.

The `live` tests call real providers and spend money. They are skipped by default: `uv run pytest -m live`. `just openapi` regenerates `docs/openapi.json` after an API change.

## Known limitations

**Evidence and answers**

- The answer is only as complete as the retrieved evidence. Thin retrieval gives more abstentions and qualified answers, not invented claims.
- The citation check is automatic. It flags sentences with no supporting citation and citations that do not support their sentence. No person reviews it.
- The numeric check adds a gap note to the answer when a supporting table lacks a number the claim states. The verdict does not change.
- A claim gets at most one follow-up search, for outdated evidence or for too few independent sources.
- Source credibility is rule-based. A model rationale is stored only for unrated sources.
- The version check is not built. A claim that names a software version is not compared with the source's version.
- Live search results change. A recorded investigation replays exactly, but it is one moment of the web.
- **Web PDFs are not read at run time.** The web and scholarly workers ingest HTML only. A PDF raises a gap, so a claim that needs a paper's table or figure from the web is not made from it. Stored PDFs are read by the ingestion job, offline.
- **Web images are whole images.** A figure found on the web is stored as one figure with its page as the source. It has no bounding box, so the claim can point to the image but not to a region of it.
- **Sources are named by their origin.** The Sources chips and citations show the publisher if one is recorded, otherwise the origin, such as a URL or a dataset id. Sources have no human title field yet.
- **No cancel.** A running investigation cannot be stopped from the API or the UI. It runs to its cap or its end.
- **Sessions live in the tab.** The session list is not stored on the server, and there is no route to read a session back after a reload.

**Evaluation**

- Judge agreement with human labels is 48 of 50 (kappa 0.92), measured on a public labelled set. It is not measured on the variants' own answers, so every accuracy figure depends on that unmeasured agreement.
- Accuracy rewards coverage of the gold answer. A correct but less complete answer counts as wrong.
- The verifier and the judge are both `openai/gpt-6-luna` in the main configuration. Their agreement may partly reflect the shared model.
- Verifier strictness moves the results. The strict and lenient readings of "supported" differ, so every rate names its reading.
- The results use dev subsets: 100 questions for B0, B2 and B3, 10 for the agents, 20 to 30 for the other checks. Dev runs use one seed. Run-to-run variation is not measured.
- The main results come from one domain, ViDoRe V3 finance. The HotpotQA result is out-of-domain.
- The gap set has 30 items, checked by hand in one pass. The second pass on 10 items was not run, so agreement is not measured.
- The final run did not complete the agent variants. The contradiction and temporal results and the open-web recording with live search are not in the final run.
- Some costs are under-recorded: entailment checks have no per-item cost, and a paid call that returns no reply is not added to the budget. Recorded spend is a floor.
- Not run: the paid vision-model comparison, the PaperQA2 external baseline, and the DocLayNet layout check. No live completion test exists for OpenAI or Gemini; the OpenAI live test only submits a batch. The Semantic Scholar live test was skipped: no key, and the shared pool refused the call.
- Licences limit use. UniDoc-Bench is CC BY-NC with terms on GPT-4.1 outputs, and OmniDocBench is research-only. Scripts download these sets, and nothing is redistributed. QAMPARI and AVerImaTeC are not built because no primary licence was found.

**Human review**

- Review needs a person. A run waits at each decision point until someone decides, so it can be slow.
- A person can choose among evidence the system found, ask for more search (at most two requests per run by default) and confirm sufficiency. A person cannot add evidence, change a verifier label or raise the answer status.
- A confirmed claim is marked as confirmed in the answer. The reviewer's confirmation is not verified evidence.
- A paused run needs its provider keys sent again when it resumes.

**Deployment**

- No hosted service is provided. Users run the project locally or on their own server, with their own keys and spend limits.
- Keys sent in a request must travel over HTTPS. The API does not refuse plain HTTP; the self-hosted stack serves HTTPS through Caddy.
- With the default `localhost`, Caddy's certificate is internal, so browsers warn until the user trusts it. A public domain's HTTPS path has not been checked on a live domain.
- The rate limits, the failed-key throttle, the admission lock and the daily cap hold within one API process.

**Future work (after v1.0.0)**

- ConflictBank and QAMPARI adapters: not built, because the licences are unclear or not found.
- Table-structure metrics (GriTS, TEDS), once table quality is shown to limit the answers.
- The visual late-interaction retriever on a capped cloud GPU over a larger corpus. The local measurement stands, and text fusion remains the ranking path.
- A public replay demo on a free hosting space, and a hosted instance. Both need an owner decision.
- Version checks for software claims, and evaluation sets outside AI/ML.

## Security

- Credentials stay in `.env`, which is git-ignored. A gitleaks pre-commit hook blocks commits that contain secrets. A full-history scan found no leaks.
- API keys are compared in constant time. Failed key checks are throttled per client address.
- Fetched pages are untrusted. Address rules and a denylist block private and unsafe targets, robots rules apply, and fetched text is passed to the models as data through guards.
- The threat model, with assets, entry points, mitigations and residual risks, is in [docs/threat-model.md](docs/threat-model.md).
- Vulnerabilities: see [SECURITY.md](SECURITY.md).

## Licences

Substantiate's code is MIT (see [LICENSE](LICENSE)).

- **Dependencies.** Most shipped packages are MIT, BSD or Apache-2.0. `psycopg` is LGPL-3.0, used unmodified as a library. Some packages are MPL-2.0 (file-level copyleft) and are not changed. The licence check runs in CI and fails on GPL or AGPL.
- **Models.** The embedder and reranker are Apache-2.0. Docling's models are CDLA-Permissive-2.0 and Apache-2.0. Hosted models are used under each provider's terms.
- **Datasets** are not redistributed. The download scripts fetch them from their hosts. Some sets carry non-commercial or research-only terms, and results on them are reported with those terms in mind.

## Roadmap

| Milestone | Status |
|---|---|
| M0 to M6: scaffold, domain and storage, evaluation harness, ingestion, hybrid retrieval, verification, agentic orchestration | Done |
| M7: API and inspection UI (`v0.1.0`) | Done |
| M8: remaining datasets, gap set, ablations and the full run | Done with recorded gaps (see Known limitations) |
| M9: security and cost hardening | Done |
| M10: documentation, technical report, public demo and `v1.0.0` release | In progress: this README and the self-hosting steps are done. The technical report, the public replay demo and the release are not done |

## Related work

PaperQA2, sufficient-context autoraters, SURE-RAG and TechRAG each cover part of this problem: cited answers from papers, sufficiency signals, set-level sufficiency and multimodal agentic retrieval. Claim-level verification, sufficiency gating and lineage-aware corroboration also exist in prior work. This project does not claim a new algorithm. It tests whether combining them under one inspectable evidence record improves verifiable answers, and at what cost, against baselines and a published reference system.

## License

MIT. See [LICENSE](LICENSE).
