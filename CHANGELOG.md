# Changelog

All notable changes to this project are recorded here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project uses
[Semantic Versioning](https://semver.org/).

## [0.1.0]

First checkpoint: the whole pipeline runs end to end through the API and the UI.

### Added

- Domain models for sources, evidence, claims, relationships, investigations,
  trace events and evidence bundles, with a budget model and source rules
  (independence, tiering, temporal relevance, sufficiency, answer status).
- PostgreSQL storage with pgvector in `persistent` and `session` schemas, Alembic
  migrations, and purge of session data.
- LLM gateway over LiteLLM with structured output, validation and retry, budget
  enforcement, tier-to-model configuration, record and replay, batch helper, and
  per-call cost logging.
- Evaluation harness: dataset adapters (ViDoRe V3, UniDoc-Bench, MMDocRAG,
  SciClaimEval, SciVer, MuSciClaims, SciFact, QASPER), retrieval, citation,
  entailment, contradiction, temporal and source metrics, paired bootstrap
  intervals, answer-correctness judge, experiment runner and MLflow logging.
- Ingestion: fetcher with robots.txt and SSRF protection, HTML and PDF parsing,
  tables, figures, chunking, embeddings, pgvector and full-text indexing, and an
  idempotent, resumable ingest job.
- Hybrid retrieval: keyword, dense, metadata filters, reciprocal rank fusion and
  cross-encoder reranking, with providers for Tavily, arXiv, OpenAlex, Crossref,
  GitHub and a provider registry with per-provider limits.
- Verification: query interpretation, claim decomposition, relationship verifier,
  source credibility, temporal and version checks, contradiction detection,
  numeric checks against tables, escalation cascade, and citation checks.
- Agents: LangGraph orchestration with web, scholarly and code, and multimodal
  workers, prompt-injection guards, bound enforcement, sufficiency-driven loop,
  contradiction and outdated-evidence follow-ups, and partial-failure handling.
- Baselines B0 to B6 with recorded dev-subset results.
- FastAPI service with API-key auth, CORS, input limits, rate limiting, session
  expiry, investigation export (JSON and Markdown), and an OpenAPI schema checked
  in CI.
- Gradio UI with question and answer, claims and evidence panel, page image
  viewer with bounding-box highlight, trace and cost panel, and follow-up
  questions.
- Request tracing with request and investigation ids.
- Docker image, Compose profiles for CPU, GPU and vLLM, and CI jobs for lint,
  type check, import contracts, tests, integration tests and a compose smoke test.

### Known limitations

- Results are on small development subsets. The agent results use 10 questions
  from ViDoRe V3 finance_en (see `docs/results/agents.md`).
- The remaining datasets, the gap set, ablations, security hardening and the
  public demo are not part of this release. They are planned for `v1.0.0`.
- The local vLLM tier is optional and depends on the hardware check in ADR 0004.
