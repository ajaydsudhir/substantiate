# Substantiate

An evidence-centric, multimodal, agentic RAG system for investigating technical questions. It returns answers whose claims are traced to source evidence, and says plainly when the evidence is weak, outdated, contradictory or missing.

Status: design phase. No code yet. See [Roadmap](#roadmap).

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

An orchestrator agent runs a fixed investigation lifecycle and makes evidence-aware decisions inside it. Three bounded worker agents search for evidence:

- a web worker that finds and fetches original sources,
- a scholarly and code worker that queries papers, repositories and documentation,
- a multimodal worker that reads tables, figures and charts, called only when a claim needs that kind of evidence.

A separate verification step classifies each claim-evidence pair as supports, contradicts, partially supports, contextualizes, does not address, or insufficient information. It also records source type and publication date. The orchestrator then applies a rule-based sufficiency check and either sends targeted follow-up tasks to the workers or answers.

The orchestration uses LangGraph. Schemas and decision rules live in a framework-independent package, so the framework can be replaced and the domain extended.

Whether multiple agents are worth their cost is a hypothesis. The evaluation includes a single-agent pipeline as a baseline to test it.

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

The system does not report invented confidence scores. Every answer comes with an inspectable investigation record. In this version, human oversight means inspection of evidence and trace, with intervention added later.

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
| Knowledge conflicts | WikiContradict (ConflictBank later) |
| Temporal relevance | FreshQA, PAT-Questions (HoH later) |

Supplementary benchmarks (HotpotQA, HoVer, FEVEROUS and AVeriTeC, LAB-Bench, ChartQAPro, QAMPARI) are added only if time allows and are labelled out-of-domain where they are. Document parsers are compared on OmniDocBench and DocLayNet samples. Licences differ by dataset, so scripts download data and never redistribute it. The full mapping is in [docs/architecture.md](docs/architecture.md), section 8.

No public benchmark covers source credibility, sufficiency decisions or AI/ML-specific questions, so a small hand-verified set of about 30 questions fills that gap. Runs are reproducible: pinned models and prompts, recorded search and model responses, tracked configurations, repeated runs with confidence intervals. Limitations such as judge bias, small sample sizes and domain mismatch will be reported with the results.

## Positioning

Claim-level verification, sufficiency checks, source-independence rules and multimodal agentic retrieval each exist in prior work, including PaperQA2, sufficient-context autoraters, SURE-RAG and TechRAG. This project does not claim a new algorithm. It tests whether combining them under one inspectable evidence record improves verifiable answers, and at what cost, against baselines and a published reference system. Prior art is listed in [docs/architecture.md](docs/architecture.md), section 12.

## Cost

The project runs on a laptop with an RTX 4050 (6 GB) and a small API budget. Local models handle embeddings, reranking and cheap triage. Hosted models handle reasoning, verification and figure reading, called through LiteLLM with per-run budget limits, prompt caching, batch pricing for evaluation, and a cascade that escalates to a stronger model only when a cheaper one is uncertain or disagrees. Cloud GPU rental is not planned for inference.

## Technology

Python 3.14, FastAPI, LangGraph, PostgreSQL with pgvector, PyTorch, LiteLLM, optional vLLM for local inference, Gradio for the inspection UI, MLflow for experiment tracking, Docker, uv, ruff and ty, pytest, GitHub Actions. Tavily provides live web search. Choices that depend on measurement, such as PDF parsers, embedding models and the model for each cost tier, are decided in the first milestone and recorded as architecture decision records.

## Roadmap

| Milestone | Outcome |
|---|---|
| M0 | Repository scaffold, CI, and spikes on the open technical questions |
| M1 | Domain model and storage |
| M2 | Evaluation harness and baselines |
| M3 | Ingestion of text, tables and figures |
| M4 | Hybrid retrieval |
| M5 | Claim verification |
| M6 | Agentic orchestration with workers |
| M7 | API and inspection UI |
| M8 | Remaining datasets, gap set and ablations |
| M9 | Security and cost hardening |
| M10 | Documentation, technical report and public demo |

Each milestone has acceptance criteria defined in the architecture document.

## Success criteria

The project succeeds if it delivers:

1. A working system whose answers link claims to source evidence.
2. Detection of unsupported and contradictory claims, with explicit handling of source quality, age and uncertainty.
3. Investigation that adapts to what is missing instead of retrieving indiscriminately.
4. Measured comparison with RAG baselines, with reproducible experiments.
5. A tested, containerized, documented system with a public demo and a technical report.

## License

See [LICENSE](LICENSE).
