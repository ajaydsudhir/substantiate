# Substantiate

An evidence-centric, multimodal, agentic RAG system for investigating technical questions. It returns answers whose claims are traced to source evidence, and says plainly when the evidence is weak, outdated, contradictory or missing.

Status: version 0.1.0, the first checkpoint. The whole pipeline runs end to end through the API and the Gradio UI, with baseline results on small development subsets. Version 1.0.0 adds the remaining datasets, the verified gap set, full evaluation runs, the public demo and the technical report. See [Roadmap](#roadmap) and [CHANGELOG.md](CHANGELOG.md).

## Quick start

Requirements: Python 3.14 (`uv` installs it), `uv`, `just`, and Docker with Compose.

```bash
uv sync                      # install dependencies (app and dev groups)
cp .env.example .env         # then set POSTGRES_* and, optionally, provider keys
just up                      # start Postgres with pgvector and the mlflow database
just migrate                 # apply database migrations
just api                     # API on http://127.0.0.1:8000 (needs API_KEYS; see the OpenAPI schema in docs/openapi.json)
just ui                      # chat frontend at http://127.0.0.1:8000/app/ (served by the API)
```

### Ask a question and read the evidence

1. Open `http://127.0.0.1:8000/app/`.
2. Enter your `API_KEYS` value in **Access key**.
3. Enter a provider key in its field only if it is not in `.env`. **Save for this tab** keeps the keys in the browser session only; the server does not store them.
4. Type a question and press **Ask**. The answer appears with its status, a trace and a cost bar. **Low-cost mode** uses the cheap model only and lower limits.
5. Each claim has an evidence icon. Click it to open the source excerpt. Tables and figures open the page image with the evidence box drawn on it.

If a needed provider key is missing, the run stops before any model call and names the variable.

### Screenshots

Replay mode of the chat frontend, showing a recorded answer. It needs no keys and makes no model calls.

![Answer, claims and trace, with the status bar and cost](assets/screenshots/replay-answer.png)

The status bar gives the answer status, confidence and spend. Each claim shows its verification status. The trace lists each step with its cost.

![Evidence view with the source page image](assets/screenshots/replay-evidence.png)

The evidence view shows each item's type, the source with its date and credibility tier, the excerpt, and the page of the source.

To serve the project over HTTPS on your own machine or server with Docker Compose, see [docs/self-hosting.md](docs/self-hosting.md).

### Set up your keys

Every key below is yours. The project uses only the keys you put in your own `.env`, and it makes paid calls with them. Keep `.env` on your machine: it is git-ignored, and you must never commit it.

| Variable | Used for | Needed |
|---|---|---|
| `DATABASE_URL`, `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB` | Local Postgres (`just up`) | Yes |
| `API_KEYS` | Your own access key for the API. Generate one with the command in [docs/development.md](docs/development.md). `just api` refuses to start without it | Yes |
| `OPENAI_API_KEY` | Cheap model tier, and the fallback of the strong tier (`src/substantiate/llm/tiers.yaml`) | Yes, for questions |
| `ANTHROPIC_API_KEY` | Strong model tier (`src/substantiate/llm/tiers.yaml`) | Yes, for questions |
| `GEMINI_API_KEY` | Vision model for figures and tables | Yes, for multimodal questions |
| `TAVILY_API_KEY` | Live web search. Without it, each search reports a gap | Recommended |
| `HF_TOKEN` | Read token for gated benchmark downloads (`just data`) | Only for those datasets |

Set a monthly spend limit on each provider account before you add its key. Each question has a cost cap (`INVESTIGATION_COST_CAP_USD`, default 0.50 USD) and each UTC day has a cap (`DAILY_COST_CAP_USD`, default 5.00 USD). Both are in `src/substantiate/settings.py`. A question that reaches its cap stops there.

**Keys in a request.** `POST /v1/sessions/{id}/ask` and `POST /v1/investigations/{id}/decisions` accept a `keys` object (`openai_api_key`, `anthropic_api_key`, `gemini_api_key`, `tavily_api_key`). A key sent in a request replaces the one in `.env` for that run only. The server never stores, logs, traces or exports it, and the database holds no key. Send keys only over HTTPS: the production stack serves HTTPS through Caddy, but the API does not refuse plain HTTP. A run whose tier has no key, from the request or `.env`, stops before any model call and its failure names the variable. A missing Tavily key reports a gap, as before. A paused run needs its keys sent again when it resumes, and a key is held in memory only while its run executes.

Once `.env` has these values, `just api` and `just ui` run. With `API_KEYS` set, the interactive docs at `/docs` are off, so call the API with the `X-API-Key` header.

Checks, as run in CI:

```bash
just lint        # ruff, ruff format check, import contracts
just typecheck   # ty
just test        # pytest (database tests need SUBSTANTIATE_TEST_DATABASE_URL; see docs/development.md)
```

The `live` tests call real providers and are skipped by default. They need API keys and spend money. Setup steps, including the git hooks, are in [docs/development.md](docs/development.md).

## Repository layout

- `src/substantiate/`: the package. `domain/` holds the pure rules and models with no other package imports. `llm/` is the model gateway, `storage/` the PostgreSQL layer, `ingestion/` the fetch and parse pipeline, `retrieval/` the search and fusion code, `verification/` the claim checks, `agents/` and `orchestration/` the workers and the LangGraph investigation, `evaluation/` the benchmark harness, `api/` the FastAPI service and `ui/` the Gradio app.
- `tests/`: unit tests, fixture-based tests and the database tests.
- `migrations/`: Alembic migrations. `docker/`: database init script and the MLflow image.
- `spikes/`: measurement scripts behind the decision records. They are not part of the package.
- `docs/`: [development guide](docs/development.md), [API schema](docs/openapi.json), [threat model](docs/threat-model.md), [decision records](docs/adr/), and [results](docs/results/).

## Problem

Conventional RAG retrieves passages and generates fluent answers, but it does not check whether the passages support what was written. An answer can cite evidence that is irrelevant, outdated, incomplete or misread. Existing systems give little help in deciding:

- whether a source actually supports a claim,
- whether the source is reliable and the evidence current,
- whether sources agree,
- whether enough evidence has been gathered, or whether more searching is worth the cost.

Substantiate treats these as the core task rather than a post-processing step.

## Users and scope

Intended users are AI/ML researchers and engineers, technical architects, and anyone who has to evaluate a technology or verify a technical claim. The first domain is AI/ML research and tooling: papers, benchmark reports, model cards, repositories, release notes, official announcements, and the figures and tables inside them. The design keeps domain-specific logic out of the core so other technical domains can be added later.

Example questions:

- How do two models compare on reasoning, according to published benchmarks?
- Does this paper show the improvement its abstract claims?
- What are the documented limitations of this RAG architecture?
- Where do recent papers on agentic RAG disagree?
- Does this framework's latest release support a given capability?

Follow-up questions are supported within a session, which keeps its claims, evidence and findings. Persistence across sessions is out of scope for now.

## Approach

The system does not answer from the model's memory. For each query it first looks for evidence in its knowledge base and on the web, ingests the relevant sources, and checks whether the evidence is enough to answer. Only then does it draft the answer. Each claim in the answer links to the source passages it was drafted from. If the evidence is not enough, the answer says what could not be established.

An orchestrator agent runs a fixed investigation lifecycle and makes evidence-aware decisions inside it. Three bounded worker agents search for evidence:

- a web worker that finds and fetches original sources,
- a scholarly and code worker that queries papers, repositories and documentation,
- a multimodal worker that reads tables, figures and charts, called only when a claim needs that kind of evidence.

A separate verification step classifies each claim-evidence pair as supports, contradicts, partially supports, contextualizes, does not address, or insufficient information. It also records source type and publication date. The orchestrator then applies a rule-based sufficiency check and either sends targeted follow-up tasks to the workers or answers.

The orchestration uses LangGraph. Schemas and decision rules live in a framework-independent package, so the framework can be replaced and the domain extended.

Whether multiple agents are worth their cost is a hypothesis. The evaluation includes a single-agent pipeline as a baseline to test it.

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

The evidence-first flow (ADR 0017). The answer is written only after retrieval and verification. Human review (ADR 0018) pauses a run at fixed decision points.

The system design, module interfaces and diagrams are in [docs/architecture.md](docs/architecture.md).

## Evidence model

Every substantive claim in an answer must trace to evidence at the smallest useful unit: a passage, a table cell with its context, a chart trend, a code block or a documentation section.

| Entity | Holds |
|---|---|
| Investigation | query, session, status, timestamps |
| Claim | text, type, conditions, temporal scope, required evidence, verification status |
| Source | type, origin, author or publisher, date and version, provenance |
| Evidence | extracted content, modality, location in the source, extraction method |
| Evidence relationship | claim, evidence, relationship type, explanation, verification method |

Source credibility is assessed separately from evidence quality, using categories with a stated rationale rather than a numeric score.

Persistent storage holds source documents, extracted content, embeddings and indexes. Session storage holds investigations, claims, relationships and agent state, and is deleted when the session ends.

## Retrieval

Search is used to discover sources. Important claims are checked against the retrieved original document, not the search snippet. Retrieval combines a persistent knowledge base with live discovery, using BM25 keyword search, dense vectors, metadata filters, rank fusion and reranking. Free scholarly and code APIs are queried before paid web search. All providers sit behind one interface.

## Answer policy

| Evidence state | Response |
|---|---|
| Strong | A supported conclusion |
| Limited | A qualified conclusion |
| Contradictory | The competing findings and why they differ |
| Outdated | The age of the evidence, plus a search for newer sources |
| Unreliable | The reliability concerns |
| Insufficient | What cannot be established |
| None | A statement that no reliable answer can be given |

The system does not report invented confidence scores. Every answer comes with an inspectable investigation record. A person can take part at fixed decision points: when a claim has conflicting evidence, or when the evidence may not be enough. There the person can choose evidence, ask for more search on a claim, or confirm sufficiency. A person cannot raise an answer's status or add evidence the system did not find. Every decision is recorded in the trace.

## Method

**Problem.** See [Problem](#problem). The method asks, for every part of an answer: was it traced to evidence that was found and checked, and was that evidence judged sufficient?

**Steps.** For each question the system runs these steps in order:

1. Interpret the query and decompose it into investigation questions with their evidence requirements. No answer text is written here (ADR 0017).
2. Check the knowledge base for stored passages that answer each question.
3. Search the web and scholarly sources for what the knowledge base lacks, and ingest the relevant original documents, not the search snippets.
4. Verify each claim-evidence pair for relationship, source tier and date.
5. Extract candidate claims from the retrieved passages. A candidate is accepted only when its cited passage supports it. A candidate that another retrieved passage contradicts is kept as a contradicted claim.
6. Apply the sufficiency rule. Missing or outdated evidence leads to another search. Conflicting evidence leads to a bounded investigation.
7. At fixed decision points (conflicting evidence, or insufficient evidence with budget left) pause for a person, who may choose evidence, ask for more search or confirm sufficiency (ADR 0018). A person cannot add evidence the system did not find or change a verifier label.
8. Draft the answer from accepted claims only. A sentence that cites no accepted claim is removed.
9. Show each sentence with links to its claim and evidence, and state what could not be established.

**Evidence.** See [Evidence model](#evidence-model). Each answer sentence maps to a claim, and each claim lists its evidence with the source and the display type (text, table, image or document).

**Limit.** The answer is only as complete as the evidence the system retrieves. When retrieval is thin, the system abstains or qualifies its answer more often, and the answer says so. It does not fill the gap from the model's memory. On the 30-item gap set with the freshness rule on, the pipeline abstained on 2 of the 10 items whose gold status was `insufficient` (full results in `docs/results/summary.md`).

**Related work.** See [Positioning](#positioning).

## API

The API lives under `/v1`. The schema is in [docs/openapi.json](docs/openapi.json), which CI regenerates and compares on each push and pull request to `main`. Every route except `GET /v1/health` needs the `X-API-Key` header when `API_KEYS` is set.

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

The chat frontend is served at `/app` and calls these routes. The schema does not yet declare the `X-API-Key` security scheme, so generated clients will not send the header automatically.

## Evaluation

Evaluation comes first in the build order. Every component is compared with a baseline.

Variants: closed-book LLM, naive dense RAG, hybrid RAG, hybrid RAG with verification, a single-agent adaptive pipeline, and the full multi-agent system, with ablations of each worker, the verifier, the sufficiency rule and the multimodal worker. PaperQA2, a published open-source system for cited answers from papers, runs as an external reference baseline.

Metrics: answer correctness, claim-evidence entailment, citation precision and recall, evidence relevance and coverage, retrieval recall and precision, evidence localization, contradiction detection, temporal correctness, latency, and cost per correct answer.

Datasets come from public benchmarks first:

| Capability | Datasets |
|---|---|
| Multi-document multimodal retrieval and evidence localization | ViDoRe V3 |
| Multimodal evidence extraction and quote selection | UniDoc-Bench, MMDocRAG |
| Claim verification | SciClaimEval, SciVer, MuSciClaims, SciFact |
| Questions over scientific papers | QASPER |
| Text retrieval sanity check | BEIR (SciFact, SCIDOCS) |
| Knowledge conflicts | WikiContradict |
| Temporal relevance | FreshQA, HoH-QAs |

Supplementary benchmarks (HotpotQA, FEVEROUS, AVeriTeC, LAB-Bench, ChartQAPro) are labelled out-of-domain. QAMPARI is not built, because no primary licence was found. HoVer is not used, because it states no data licence. Document parsers are compared on OmniDocBench and DocLayNet samples. Licences differ by dataset, so scripts download data and never redistribute it. The full mapping is in [docs/architecture.md](docs/architecture.md), section 8.

No public benchmark covers source credibility, sufficiency decisions or AI/ML-specific questions, so a small hand-verified set of about 30 questions fills that gap. Runs are reproducible: pinned models and prompts, recorded search and model responses, tracked configurations, repeated runs with confidence intervals. Limitations such as judge bias, small sample sizes and domain mismatch will be reported with the results.

### Reproduce one experiment

This reproduces the SciFact check: the evidence-first pipeline and the closed-book baseline B0 on 20 SciFact dev claims. It needs `OPENAI_API_KEY` and `ANTHROPIC_API_KEY` in `.env`, and costs about USD 0.06 at the models in `src/substantiate/llm/tiers.yaml`. Set a monthly spend limit on those accounts first.

1. Download the data. This needs no key, and files already present are skipped:

   ```bash
   just data scifact
   ```

2. Ingestion is not needed for this experiment. SciFact is read from `data/raw/scifact` and its corpus is built in memory. The ingestion job (`uv run --group ml python -m substantiate.ingestion.job --dataset vidore-finance`, after `just up` and `just migrate`) builds the ViDoRe and knowledge-base stores, which this experiment does not use.

3. Run the experiment with a spend cap:

   ```bash
   uv run python -m substantiate.evaluation.evidence_first --dataset scifact --cap-usd 0.10 --out data/runs/reproduce-scifact
   ```

   The run stops at the cap. A run that is interrupted resumes from the files it has written when you run the same command again.

4. Read the result in `data/runs/reproduce-scifact/summary.json`. The recorded result is the SciFact table in `docs/results/tables/evidence_first.md`. `--out` keeps the recorded run in `data/runs/evidence-first-scifact` unchanged. Model outputs can differ between runs, so expect the rates to move by a few questions out of 20.

To rebuild every results table from the recorded run folders, run `uv run python -m substantiate.evaluation.report_tables`. It rewrites `docs/results/tables`.

## Experiments

Models are set in `src/substantiate/llm/tiers.yaml`. The runs below used these:

| Role | Model |
|---|---|
| Cheap tier (extraction, routine verification) | `openai/gpt-6-luna` |
| Strong tier (drafting, disputed verifications) | `anthropic/claude-haiku-5-5`, fallback `openai/gpt-6-luna` |
| Vision tier (tables and figures) | `gemini/gemini-3.5-flash-lite` (provisional) |
| Verifier and generator in the ViDoRe baselines | `anthropic/claude-haiku-5-5` |
| Judge (grading only) | `openai/gpt-6-luna` |

Datasets with results in the final run (`data/runs/final-274`, summarised in `docs/results/summary.md`):

| Dataset | Questions | Used for |
|---|---|---|
| ViDoRe V3, finance (dev) | 100 (baselines), 10 (agent variants) | B0 to B6 |
| Gap set (verified) | 30 | Evidence-first status and abstention |
| SciFact (dev) | 20 | Evidence-first grounding (no gold status) |
| HotpotQA | 20 | Out-of-domain check, labelled |

Variants and metrics are described in [Evaluation](#evaluation). Results are bootstrap intervals from the runner (seed 1).

- **ViDoRe, 100 questions.** Accuracy: B0 0.11 (0.06 to 0.17), B2 hybrid RAG 0.36 (0.27 to 0.45), B3 hybrid with verification 0.27 (0.18 to 0.36). B3 minus B2 is −0.09 (−0.15 to −0.03). B3 abstains on 28 questions and has higher citation precision (0.60 against 0.34). Verification lowers accuracy on this set and raises citation precision.
- **ViDoRe, agent variants.** B4 to B6 each stopped after 5 of 10 answers at their per-variant budget. Their numbers are not comparable with B3 and are not reported as results.
- **Gap set, 30 items.** Evidence-first answered 28 and abstained on 2. Citation pass 1.00 and no unsupported sentences. With the freshness rule on, status agreement with gold is 0.00. With the rule off (step 257 run), agreement is 0.50 (0.33 to 0.67), below 0.60 for always answering `limited`.
- **SciFact, 20 claims.** Evidence-first answer rate 0.90, citation pass 1.00. The B0 answer rate is 0.95.
- **HotpotQA, 20 questions (out-of-domain).** Answer F1: evidence-first 0.046 (0.03 to 0.07), B0 0.095 (0.06 to 0.13). B0 scores higher here, and the cause is not checked.

Cost per question, from the same runs: evidence-first about USD 0.002 to 0.007, B3 about USD 0.001, and the agent variants about USD 0.017. The full cost table is in `docs/results/cost.md`.

## Positioning

Claim-level verification, sufficiency checks, source-independence rules and multimodal agentic retrieval each exist in prior work, including PaperQA2, sufficient-context autoraters, SURE-RAG and TechRAG. This project does not claim a new algorithm. It tests whether combining them under one inspectable evidence record improves verifiable answers, and at what cost, against baselines and a published reference system. Prior art is listed in [docs/architecture.md](docs/architecture.md), section 12.

## Cost

The project runs on a laptop with an RTX 4050 (6 GB) and a small API budget. Local models handle embeddings and reranking. Hosted models handle reasoning, verification and figure reading, called through LiteLLM with per-run budget limits, a batch helper for evaluation, and a cascade that escalates to a stronger model only when a cheaper one disagrees. A local LLM tier is not wired in yet (see [ADR 0004](docs/adr/0004-local-model-tier.md)). Cloud GPU rental is not planned for inference.

Each investigation has a dollar, token, call and time limit, and the service has a per-day spending cap and a kill switch. The caps are set in `src/substantiate/settings.py`. The time limit covers model calls only.

## Technology

Python 3.14, FastAPI, LangGraph, PostgreSQL with pgvector, PyTorch, LiteLLM, optional vLLM for local inference, a plain HTML and JavaScript chat frontend served by the API, MLflow for experiment tracking, Docker, uv, ruff and ty, pytest, GitHub Actions. Tavily provides live web search. Choices that depend on measurement, such as PDF parsers, embedding models and the model for each cost tier, are decided in the first milestone and recorded as architecture decision records.

## Decisions

| Decision | Status | Summary |
|---|---|---|
| [0015 Demo hosting](docs/adr/0015-demo-hosting.md) | Superseded by 0016 | A paid VPS for a live demo and a free Space for the replay |
| 0016 Local and self-hosted use only | Accepted | No paid hosted service. The free replay demo is the public page. Users run the project with their own keys, locally or self-hosted. The owner host, deploy workflow and uptime checks are dropped, because they cost money |
| [0017 Evidence-first answers](docs/adr/0017-evidence-first-answers.md) | Accepted and implemented | The model writes answer claims only after evidence is retrieved and verified. Decomposition yields questions, not assertions. Claims are extracted from retrieved passages and checked before drafting. Closed-book B0 stays as the comparison |
| [0018 Human review](docs/adr/0018-human-review.md) | Accepted and implemented | A person is asked at fixed decision points (conflicting evidence, insufficient evidence with budget left). Chooses evidence among those found, or asks for more search. Cannot raise the answer status or add evidence. Every decision is in the trace |
| [0019 Read-only replay](docs/adr/0019-read-only-replay.md) | Accepted and implemented | The API serves recorded investigations from files through the same routes and frontend (`just replay`). No database, no model or search call, no keys, no decisions. Only recorded questions can be asked. Recordings are added in step 267 |
| Rule-based answer confidence | Accepted (rule v1, `src/substantiate/domain/answer_confidence.py`) | Shown next to the answer status as none, low, medium or high, from verified counts, independent sources, contradictions and gaps. Not a model's self-rating. A percentage is shown only after calibration against the gold set, once it exists |
| Chat frontend | Accepted (step 262) | Plain HTML, CSS and JavaScript with no build step, served by the API at `/app` (`src/substantiate/web`). Server text is set with `textContent` only. Keys sit in `sessionStorage` for the tab and are sent per request. Gradio stays until step 265. Browser check: `docs/results/chat_ui.md` |
| Supplementary multimodal and fact-checking loaders | Accepted | Out-of-domain, labelled. FEVEROUS (CC BY-SA 3.0), LAB-Bench FigQA and TableQA (CC BY-SA 4.0) and ChartQAPro (MIT) load for evaluation. AVeriTeC (CC BY-NC 4.0 per its page) loads offline only and never reaches the public demo. QAMPARI is not built: no primary licence was found |

## Roadmap

| Milestone | Outcome | Status |
|---|---|---|
| M0 | Repository scaffold, CI, and spikes on the open technical questions | Done |
| M1 | Domain model and storage | Done |
| M2 | Evaluation harness and baselines | Done |
| M3 | Ingestion of text, tables and figures | Done |
| M4 | Hybrid retrieval | Done |
| M5 | Claim verification | Done |
| M6 | Agentic orchestration with workers | Done |
| M7 | API and inspection UI | Done (v0.1.0) |
| M8 | Remaining datasets, gap set and ablations | In progress: dataset adapters and ablation configurations exist; the gap set, the remaining supplementary adapters and the full run are pending |
| M9 | Security and cost hardening | Built; the second review's findings are fixed; design limits are in [Known limitations](#known-limitations) |
| M10 | Documentation, technical report and public demo | Not started |

Each milestone has acceptance criteria defined in the architecture document.

## Known limitations

**Evidence and answers**

- The answer is only as complete as the retrieved evidence. Thin retrieval gives more abstentions and qualified answers, not invented claims.
- The citation check is automatic. It flags sentences with no supporting citation and citations that do not support their sentence. No person reviews it.
- The numeric check adds a gap note to the answer when a supporting table lacks a number the claim states. The verdict does not change.
- A claim gets at most one follow-up search, for outdated evidence or for too few independent sources.
- Source credibility is rule-based. A model rationale is stored only for unrated sources.
- The version check is not built. A claim that names a software version is not compared with the source's version.
- Live search results change. A recorded investigation replays exactly, but it is one moment of the web.

**Evaluation**

- Judge agreement with human labels is 48 of 50 (kappa 0.92), measured on a public labelled set. It is not measured on the variants' own answers, so every accuracy figure depends on that unmeasured agreement.
- Accuracy rewards coverage of the gold answer. A correct but less complete answer counts as wrong.
- The verifier and the judge are both `openai/gpt-6-luna` in the main configuration. Their agreement may partly reflect the shared model.
- Verifier strictness moves the results. The strict and lenient readings of "supported" differ, so every rate names its reading.
- The results use dev subsets: 100 questions for B0, B2 and B3, 10 for the agents, 20 to 30 for the other checks. Dev runs use one seed. Run-to-run variation is not measured.
- The main results come from one domain, AI/ML and ViDoRe V3 finance. The HotpotQA result is out-of-domain, and on F1 the closed-book baseline scores higher.
- The gap set has 30 items, checked by hand in one pass. The second pass on 10 items was not run, so agreement is not measured.
- The final run did not complete the agent variants: B4 to B6 stopped after 5 of 10 answers at their budget. The contradiction and temporal results and the open-web recording with live search are not in the final run.
- Some costs are under-recorded: entailment checks have no per-item cost, and a paid call that returns no reply is not added to the budget. Recorded spend is a floor.
- Not run: the paid vision-model comparison (plan D1), the PaperQA2 external baseline (plan D2 and D3), and the DocLayNet layout check (plan D6). No live completion test exists for OpenAI or Gemini; the OpenAI live test only submits a batch. The Semantic Scholar live test was skipped: no key, and the shared pool refused the call.
- Licences limit use. UniDoc-Bench is CC BY-NC with terms on GPT-4.1 outputs, and OmniDocBench is research-only. Scripts download these sets, and nothing is redistributed. QAMPARI and AVerImaTeC are not built because no primary licence was found.

**Human review**

- Review needs a person. A run waits at each decision point until someone decides, so it can be slow.
- A person can choose among evidence the system found, ask for more search (at most two requests per run by default) and confirm sufficiency. A person cannot add evidence, change a verifier label or raise the answer status.
- A confirmed claim is marked as confirmed in the answer. The reviewer's confirmation is not verified evidence.
- A paused run needs its provider keys sent again when it resumes.

**Deployment and security**

- No hosted service is provided (ADR 0016). Users run the project locally or on their own server, with their own keys and spend limits.
- Keys sent in a request must travel over HTTPS. The API does not refuse plain HTTP; the self-hosted stack serves HTTPS through Caddy.
- With the default `localhost`, Caddy's certificate is internal, so browsers warn until the user trusts it. A public domain's HTTPS path has not been checked on a live domain.
- The rate limits, the failed-key throttle, the admission lock and the daily cap hold within one API process.
- The OpenAPI schema does not declare the `X-API-Key` scheme, so generated clients do not send the header.
- Spend caps apply per investigation and per UTC day. Provider accounts need their own monthly limits.

**Future work (after v1.0.0)**

- ConflictBank adapter. Not built: the licence is unclear.
- QAMPARI adapter. Not built: no primary licence was found.
- Table-structure metrics (GriTS, TEDS) on SciTSR or PubTabNet, once table quality is shown to limit the answers.
- The visual late-interaction retriever on a capped cloud GPU over a larger corpus. The local measurement stands, and text fusion remains the ranking path.
- Uptime monitoring and log access, only if a hosted instance is run.
- Version check for software claims.
- Evaluation sets and gap-set topics outside AI/ML.

## Success criteria

The project succeeds if it delivers:

1. A working system whose answers link claims to source evidence.
2. Detection of unsupported and contradictory claims, with explicit handling of source quality, age and uncertainty.
3. Investigation that adapts to what is missing instead of retrieving indiscriminately.
4. Measured comparison with RAG baselines, with reproducible experiments.
5. A tested, containerized, documented system with a public demo and a technical report.

## License

See [LICENSE](LICENSE).
