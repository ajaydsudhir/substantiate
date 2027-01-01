# Architecture decision records

An architecture decision record (ADR) states one decision that is hard to reverse, why it was made, what was rejected, and what follows from it. Each ADR has a number that never changes, and the code cites these numbers in comments (for example "ADR 0005"). To add one, take the next free number, add a row to the index and a section at the end of the list, and commit it with the change it describes. Do not renumber or edit an accepted ADR in place. If a decision changes, write a new ADR that says "Supersedes NNNN" and set the old status to "Superseded by NNNN". Records are public, so they must not contain secrets or personal details. A status line is optional: an ADR without one is accepted.

## Index

| ADR | Title | Status | Decision |
|---|---|---|---|
| 0001 | Record architecture decisions | Accepted | One numbered Markdown record per hard-to-reverse decision, kept in the repo. |
| 0002 | Python version | Accepted | Python 3.14 (3.14.10 pinned) for the app, tests, CI and spikes. |
| 0003 | LLM gateway | Accepted | LiteLLM behind our own `LLMClient`; only the `llm` module imports it. |
| 0004 | Local model tier | Superseded by 0021 | Optional vLLM tier, gated by a bake-off that never ran. |
| 0005 | Retrieval stack | Accepted | Qwen3-Embedding-0.6B embedder, bge-reranker-v2-m3 reranker, in-process bm25s. |
| 0006 | PDF parser | Accepted | Docling; Marker excluded for the public demo because of its model licence. |
| 0007 | Benchmark label mapping | Accepted | Binary labels map to `supports` and `contradicts`; each dataset reported separately. |
| 0008 | Vision model | Provisional | `gemini/gemini-3.5-flash-lite` for figures and tables, until the paid comparison runs. |
| 0009 | Orchestration pattern | Accepted | Workers are plain LangGraph nodes that return evidence bundles; `Send` only for dynamic fan-out. |
| 0010 | Type checker | Accepted | Keep `ty`; narrow inline suppressions with a stated reason. |
| 0011 | Storage layout | Accepted | Two Postgres schemas; evidence unique on `content_hash`, sources on `lineage_key`. |
| 0012 | Verifier model tiers | Accepted | Cheap tier `openai/gpt-6-luna`, strong tier `anthropic/claude-haiku-5-5`, chosen by a rule fixed in advance. |
| 0013 | Request tracing | Accepted | structlog context ids; no OpenTelemetry, and MLflow only for evaluation runs. |
| 0014 | Licence policy | Accepted | Block GPL and AGPL in the shipped image; allow LGPL and MPL with notices; review UNKNOWN by hand. |
| 0015 | Demo hosting (first) | Superseded by 0016 | Paid VPS for the live demo, free Space for the replay. Not cited; no section. |
| 0016 | Demo hosting (current) | Referenced, file missing | Unknown. The record is not in the repo; ADR 0015 says no paid hosted service is used. |
| 0017 | Evidence-first answers | Accepted | Answer claims are written only after evidence is retrieved and verified. |
| 0018 | Human review | Accepted | The run pauses only at fixed points; people select evidence but cannot set verifier labels. |
| 0019 | Read-only replay | Accepted | Recorded investigations are served through the same read routes, with no database, keys or model calls. |
| 0020 | Frontend stack | Accepted | Vite, React and TypeScript, built to static files served by the API at `/app/`. |
| 0021 | No local LLM tier | Accepted | All model inference uses hosted APIs in v1.0.0. Supersedes 0004. |
| 0022 | Key policy | Accepted | Four base keys required; keyless sources always on; add-on keys unlock one domain. |
| 0023 | Source gateway | Accepted | One descriptor per source, and a registry that enables sources from the keys present. |
| 0024 | Job queue | Accepted, amended | Postgres job table with leases and fencing; no Redis or Celery unless the load test fails. |
| 0025 | Sensitive data | Accepted | Classify uploads, encrypt at rest, redact before model calls, allow only approved providers, purge. |
| 0026 | Domain sources | Accepted, amended | All listed domains built in priority order; a source whose terms forbid the use is dropped. |
| 0027 | Agent roles | Accepted | Five LLM agents, each owning one output type, plus a deterministic citation check. |
| 0028 | Scout agent | Proposed | One Scout for stored, web and scholarly search. Owner review pending. |
| 0029 | Domain routing | Accepted | Domains come from the interpret step; the domain route runs only when a catalog source is enabled. |

## 0001 Record architecture decisions

**Context:** Choices that are hard to reverse were not recorded, so the same questions were reopened later.
**Decision:** Record each such decision as a numbered Markdown file in the repo, using the format in this document. Record only decisions that are hard to reverse, surprising to a later reader, and involve a real tradeoff.
**Consequences:** Reasoning stays next to the code and rejected options stay visible. Each record costs writing effort, and a superseded record is replaced by a new one, not edited away.

## 0002 Python version

**Context:** Python 3.14 is recent, so some dependencies could lack 3.14 builds. The fallback was 3.13 if a dependency blocked 3.14.
**Decision:** Use Python 3.14 (3.14.10, pinned in `.python-version`; `requires-python >=3.14.10`) for the app, tests, CI and spikes. PaperQA2 and vLLM run in their own environments and are not covered.
**Consequences:** One interpreter serves all application code. Runtime problems in the LLM and PDF spikes would show only at run time, and a blocker would need a new ADR.

## 0003 LLM gateway

**Context:** The system calls hosted models from several providers and needs structured output, per-call cost, fallback, and a per-investigation budget.
**Decision:** Use LiteLLM (1.112.3, pinned in `uv.lock`) behind our own `LLMClient` interface, and only the `llm` module imports `litellm`; an import-linter contract enforces this. Budget enforcement stays in our code, because LiteLLM's budget is a process-wide counter that cannot cap one investigation.
**Consequences:** Replacing LiteLLM changes only the `llm` module. LiteLLM's global settings are process-wide, so our code must not depend on them, and each upgrade requires rerunning the LiteLLM spikes.

## 0004 Local model tier

**Context:** A local tier for high-volume triage calls was considered on a 6 GB laptop GPU.
**Decision:** Keep an optional vLLM tier (`Qwen/Qwen3-4B-AWQ`, 2048-token limit), kept only if a bake-off passed. The bake-off never ran, so ADR 0021 superseded this decision and dropped the tier.
**Consequences:** The GPU share reserved by vLLM rules out running it beside the embedder and reranker. The 2048-token limit and memory figures are kept as spike results. Code comments still cite this ADR.

## 0005 Retrieval stack

**Context:** Retrieval needs a dense embedder, a reranker and a keyword method that all run on a 6 GB GPU.
**Decision:** Use `Qwen/Qwen3-Embedding-0.6B` as the embedder, `BAAI/bge-reranker-v2-m3` as the reranker, and bm25s in the application process for keyword search. Postgres full-text search is the fallback, not the BM25 path. Spike results were on SciFact and SCIDOCS (100 queries, one run each).
**Consequences:** The stock pgvector image is enough, and all licences are permissive (Apache-2.0 or MIT). The keyword index lives in application memory and does not scale without a redesign, and the Qwen3 choice rests on one dataset pair, so both need re-checking.

## 0006 PDF parser

**Context:** Ingestion needs a parser that turns PDFs and page images into text, tables and layout regions, under a licence that allows a public demo.
**Decision:** Use Docling behind the ingestion parser interface. Marker is excluded for the demo because its weights use OpenRAIL-M terms, and MinerU and PyMuPDF are excluded because of AGPL terms. pdfplumber and pypdfium2 remain an option for born-digital PDFs.
**Consequences:** Docling peaked at about 6.5 GB on image pages, so the demo host needs a memory check. Its CPU speed is unmeasured, and a later switch costs one adapter.

## 0007 Benchmark label mapping

**Context:** The verifier and evaluation harness need labelled claim-evidence pairs. The source datasets give only binary labels.
**Decision:** Map source labels to `supports` and `contradicts` only. The other four relationship types are reported as not measured, not invented. Report each dataset separately, and do not pool them. MuSciClaims is a loader only, with 0 scored pairs and no reportable score until its licence is confirmed.
**Consequences:** Every mapping and its loss is documented, and datasets with non-commercial licences stay out of the public demo. Four of six relationship types have no ground truth, and SciVer test labels are public, so they can leak into tuning.

## 0008 Vision model

**Context:** Figure, table and chart reading needs an image-capable model that is cheap enough for the vision tier.
**Decision:** Use `gemini/gemini-3.5-flash-lite`, provisional until the paid comparison (deferred check D1) runs. It replaced `gemini/gemini-2.5-flash-lite` on 2026-12-28, after Google withdrew the old id. Its price is $0.30 per 1M input and $2.50 per 1M output tokens. Replace it if Qwen3-VL 8B beats it by more than 5 points on chart and table claims, or if structured-output failures exceed 5 percent.
**Consequences:** Image input works, but accuracy is unmeasured, so ingestion may not use the vision tier at scale until D1 runs. Public data only goes through the free tier. Switching models is a configuration change.

## 0009 Orchestration pattern

**Context:** The orchestrator is a LangGraph graph that fans out to workers, joins their results, and loops until sufficiency is reached.
**Decision:** Each worker is a plain graph node calling the framework-free `Worker.run`, and returns its `EvidenceBundle` as a state update. Use static edges for fixed workers and `Send` only for the claim-to-worker dispatch, which changes each round. The join uses plain edges, not a list-edge join, so a worker that was not sent cannot hang the run.
**Consequences:** Workers stay testable with fakes and the orchestrator owns one state schema. A worker that raises fails the run, so each worker must catch its own errors and record a gap. List state fields need explicit reducers.

## 0010 Type checker

**Context:** The project uses `ty` (1.2.0 in the dev group). The plan switches to mypy or pyright only if LangGraph or Pydantic typing causes many false positives.
**Decision:** Keep `ty`. Suppress false positives with one rule per `# ty: ignore[...]` comment on the affected line, with a stated reason. Narrow the code first. Example: `ty` rejects a plain `TypedDict` passed to `StateGraph`, which is a false positive suppressed inline. Spikes relax only `import-not-found`.
**Consequences:** One checker runs in CI, pre-commit and `just typecheck`. Switch if `src/` needs more than three suppressions for one library, or if domain code needs one. Code comments cite ADR 0009 for the `TypedDict` note, which this section covers.

## 0011 Storage layout

**Context:** Sources, evidence and vectors persist across investigations. Claims and trace events must be deletable per session. Passages and works recur under different identifiers.
**Decision:** Use one Postgres database with two schemas. `persistent` holds sources, evidence and occurrences; `session` holds sessions, investigations, claims, relationships and trace events, and a purge cascades through them. Evidence is unique on a SHA-256 `content_hash` of whitespace-normalised text, and sources are unique on `lineage_key`. Migrations use Alembic, and a test fails when they drift from the models.
**Consequences:** A session purge cannot delete knowledge-base rows, which a test checks. Identical text from two sources shares one row, so per-source counts need a join. A preprint and its journal version count once only if an alias is recorded.

## 0012 Verifier model tiers

**Context:** The verifier classifies pairs in a cheap tier and escalates disagreements to a strong tier. Candidate models were compared on labelled pairs.
**Decision:** Choose tiers by a rule fixed before the run. Discard any model with structured-output failures above 5 percent. The cheap tier is the lowest-cost model whose macro-F1 interval overlaps the best model's on every dataset. The strong tier is the best macro-F1 model, if it differs. The result is `openai/gpt-6-luna` (cheap) and `anthropic/claude-haiku-5-5` (strong), set in `src/substantiate/llm/tiers.yaml`.
**Consequences:** Intervals are wide on 70 pairs per dataset, so the cheap choice is within noise. Every figure must name the verifier model, the prompt version and the strictness reading. The cheap tier has no fallback, so a provider outage fails every cheap call.

## 0013 Request tracing

**Context:** An investigation runs for minutes across the API, workers and gateway, and its log lines must be traceable end to end.
**Decision:** Use structlog context variables, with no new dependency. Bind `request_id` per HTTP request (accepting only short plain `X-Request-ID` tokens) and `investigation_id` per run. Keep MLflow for evaluation runs only.
**Consequences:** One filter on an id shows the request and its worker logs. Span timings and cross-process traces are not recorded, and the ids follow the investigation only inside one process. OpenTelemetry is the next step if the demo becomes multi-process.

## 0014 Licence policy

**Context:** The project is MIT-licensed with a planned public demo, and the shipped image has 241 packages, some copyleft and some with no licence metadata.
**Decision:** Enforce the policy in `scripts/check_licences.py`, run in CI and by `just supply-chain`. Fail any GPL or AGPL package unless it is listed in `ACCEPTED` with an ADR reason. Fail any missing or UNKNOWN licence until the package is in `REVIEWED`, with the licence taken from its source distribution. Allow LGPL and MPL, with notices in `THIRD_PARTY.md`.
**Consequences:** Copyleft packages cannot reach the public image without a visible ADR. The check reads metadata only, so it is a gate, not legal review. Development-only dependencies are not checked.

## 0015 Demo hosting (first)

Superseded by 0016. Not cited by code, so no section is kept.

## 0016 Demo hosting (current)

Referenced by ADR 0015 and the old README, but its file is not in the repo, so its content is unknown. Restore the record, or write a new ADR, before relying on this decision.

## 0017 Evidence-first answers

**Context:** The answer must come only from evidence that was retrieved and verified. Draft-first answers let the model's memory supply unsupported sentences that still look cited.
**Decision:** Decompose the query into questions and evidence requirements only. Extract claims from retrieved passages, verify them, and only then write answer sentences. The model's memory may read the query and propose search terms, but not supply a factual statement. Template-only output is the fallback when drafting fails.
**Consequences:** Every answer sentence is a verified claim, and thin retrieval shows as insufficient evidence. Cost and latency rise, bounded by `INVESTIGATION_COST_CAP_USD`. The closed-book baseline B0 stays in evaluation to measure the cost.

## 0018 Human review

**Context:** The owner wants a person in the loop to choose evidence for a claim and to say whether it is enough.
**Decision:** Pause a run only at fixed points: conflicting evidence, or a failed sufficiency rule with budget left. A person may select or drop evidence that the run found, and may confirm sufficiency or request more search within a round limit. A person cannot add evidence, set a verifier label, or raise the answer status, and only the session's own access key can decide.
**Consequences:** Unsupported claims cannot look supported, and confirmed claims are marked in the answer. A paused run's state is stored so it survives a restart, and each decision is a trace event.

## 0019 Read-only replay

**Context:** The public demo must show real pipeline output without keys, a database or model calls, and it must not spend money or change data.
**Decision:** Read routes take a `ReadPort`. `SqlReadStore` is the default, and `ReplayStore` serves recordings (one JSON file per investigation, format version 1). `replay_app()` builds no database engine, model client or search provider, and rejects decisions with 409. Only recorded questions match, and `REPLAY_DIR` sets its settings.
**Consequences:** The demo runs the same routes and frontend as the local app. Replay cannot write or reach the network, which a test checks. New read routes must use the port, not the engine.

## 0020 Frontend stack

**Context:** The plain JavaScript UI lacks resizable panels, Markdown with tables and formulas, focus handling and a typed API contract.
**Decision:** Use Vite, React and TypeScript in strict mode. Build static files into `src/substantiate/web/`, served by the existing FastAPI mount at `/app/`. Use Radix primitives, react-resizable-panels and react-markdown, with our own components. The old UI moves to `web_legacy/` during the transition. Next.js is rejected because static export cannot set the CSP header.
**Consequences:** The API and UI share one origin, so no CORS setup is needed. Node is now a build dependency. Zod checks responses against `docs/openapi.json`, and `style-src 'unsafe-inline'` must be noted in the threat model.

## 0021 No local LLM tier

**Context:** The owner requires hosted APIs only for v1.0.0, and ADR 0004's bake-off never ran.
**Decision:** Drop local LLM inference. Reduce spend with provider prompt caching, batch APIs for evaluation, content-hash deduplication, per-run and daily caps, and record and replay. The embedder and reranker stay local, because they are not LLM tiers.
**Consequences:** One inference path is simpler to test, budget and audit, and no GPU is needed for generation. Latency and cost depend on providers, so the gateway must handle outages. An offline mode needs a new ADR.

## 0022 Key policy

**Context:** The system uses many external services. A missing key must not fail a run silently, and a user should be able to extend domains without code changes.
**Decision:** Require four base keys: `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, `GEMINI_API_KEY`, `TAVILY_API_KEY`. Keyless sources are always on, including those that take a contact identifier. Add-on keys unlock one domain each, and a source without its key is skipped and listed in the trace. Keys entered in the UI stay in the browser session.
**Consequences:** The minimum cost and setup are fixed and documented in `docs/api-keys.md`. The base keys are a hard dependency, so a keyless run needs a new ADR.

## 0023 Source gateway

**Context:** Each source has its own terms, rate limit, licence and key requirement, and without a common description the Scout would need source-specific logic.
**Decision:** Describe each source with one descriptor (id, domain, modality, key or keyless flag, licence, terms URL, rate limit, terms-checked date). A registry returns the enabled set and a reason for each disabled source. Each connector implements `SearchProvider`, and a circuit breaker records a failing source as a gap.
**Consequences:** Adding a domain means adding descriptors and connectors, with no Scout change. Terms are auditable, but every descriptor must be rechecked against provider terms at each release.

## 0024 Job queue

**Context:** Investigations take minutes and can fail midway. They must survive restarts and never lose a run, commit one node's result twice, or leave spend unrecorded.
**Decision:** Use a Postgres job table with leases and `FOR UPDATE SKIP LOCKED`, consumed by worker processes. Leases last 120 s, renewed by a heartbeat thread every 30 s. Every write checks the lease token (fencing), and each node saves its result and spend in one transaction. Only transient errors are retried, up to three attempts. Queued runs use the worker's own server keys, not UI keys. A separate queue service is considered only if the load test misses its gates.
**Consequences:** No new service is added. A killed worker's job is reclaimed within 130 s, and a paid call in flight is charged a conservative 0.05 USD on resume, so its spend is an upper bound. UI-entered keys work only for runs started in the API process.

## 0025 Sensitive data

**Context:** Users may upload health, financial or privileged legal documents that go to third-party model providers.
**Decision:** Classify uploads as public, internal, personal or sensitive-personal. Encrypt uploads and snapshots at rest with AES-GCM, redact before model calls where the task allows, refuse providers not on the approved list for the class, and purge at session close or after a retention limit (30 days proposed). Logs and traces hold identifiers and hashes only. Policy text is in `docs/security/sensitive-data.md`.
**Consequences:** Sensitive handling is explicit and testable. Redaction can miss content, so the residual risk is documented. Legal agreements such as BAAs remain the owner's responsibility.

## 0026 Domain sources

**Context:** The owner wants domain sources across many fields, and each has its own terms. Building them all is risky, and leaving them out misses the goal.
**Decision:** Build all listed domains for v1.0.0 in priority order: finance, healthcare, law, scholarly, code, government, education, sports, patents, datasets, news, environment, alternative search. A connector needs a descriptor, fixtures and a terms record. A source whose terms forbid the use is dropped. ClinicalTrials.gov, legislation.gov.uk, CORE and CKAN are dropped for v1.0.0. Unpaywall is covered by OpenAlex.
**Consequences:** Coverage matches the goal, and dropped sources stay recorded with reasons. Several licences are recorded as NOT VERIFIED, such as NOAA, football-data.org and PatentsView. The owner must confirm them before public release, and terms must be rechecked at release.

## 0027 Agent roles

**Context:** Several workers overlap on search, reading and judging, which duplicates cost and blurs ownership of decisions.
**Decision:** Use five LLM agents, each owning one output type: Orchestrator (dispatch, stop, pause), Scout (candidate sources only), Reader (exact quotes with spans, with vision, table, code and transcript as tools), Verifier (the sole acceptor of claims), and Writer (claims and answer sentences, which it cannot accept). A deterministic citation check passes or fails each sentence. A test fails if two agents write the same output type.
**Consequences:** Each decision has one owner and one evaluation point. The Reader carries many tools and needs careful budgets, and the change must pass the ablations in plan R3.

## 0028 Scout agent

**Context:** The planner dispatches separate `web` and `scholarly` workers, and the plan asks for one Scout with reason codes.
**Decision:** Use one Scout per question with three routes, in order: stored (knowledge-base check, no paid call), web (only when stored evidence is not enough), and scholarly (always, because scholarly sources cannot be replaced by web pages). Each route keeps its budget, and each evidence row keeps its reason code.
**Consequences:** Scholarly coverage is unchanged, and web calls stay gated. Whether routes run concurrently, and where the reason code is stored, are not decided here.

## 0029 Domain routing

**Context:** Add-on domain sources run only when their key is set. A run must record which sources it skipped and why.
**Decision:** The interpret step adds `domains` (zero to three values from the `Domain` enum) to `QueryInterpretation` with no extra model call. Sources are listed in `sources/catalog.py`, and a missing key is traced as `not searched: missing <VARIABLE>`. The Scout adds a `domain` route only when at least one catalog source is enabled, and shares the existing budget split.
**Consequences:** Interpret accuracy now decides which domain sources run, which the phase 12 evaluation measures. Each new connector needs a catalog entry, with its terms checked first.
