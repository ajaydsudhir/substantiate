# Threat model

This document covers the research system in this repository: the HTTP API, the React chat frontend, the ingestion of web pages and papers, the model calls, and the database. It lists what needs protecting, how each entry point is guarded, and what risk remains. Each mitigation names the code or test that implements it, so a reader can check it.

Scope and status: the project is a pre-release research prototype. There are no user accounts. The public demo is the only deployment planned, and it runs on one host with demo keys.

## Assets

| Asset | Why it matters | Where it lives |
|---|---|---|
| Provider API keys (LLM, search, scholarly) | Spending money; access to paid accounts | `.env` (git-ignored), read through `Settings`; `SecretStr` for the search key |
| Substantiate API keys | Access to the API and its spending | `API_KEYS` setting (comma-separated); the UI client reads `SUBSTANTIATE_API_KEY`; compared in constant time |
| Investigation records, claims, verdicts | The product's output; users rely on their accuracy | PostgreSQL, `persistent` and `session` schemas |
| Evidence text and page images | Copied from third-party sources; the license limits redistribution | PostgreSQL and the page store (`data/pages`) |
| Budget and spend | A public endpoint that calls paid models can run up a bill | Per-investigation cap in `domain/budget.py`; demo limits in the demo settings |
| Integrity of verdicts | The main claim of the system is that each answer is checked against sources | Verifier, answer rules and citation check |

## Entry points and trust

| Entry point | Trust level | Main data flowing in |
|---|---|---|
| HTTP API `/v1/*` | Callers hold an API key, or the API is open when no key is set | Questions, session ids, export requests |
| Gradio interface | Server-side client of the API; the browser never sees the key | Same as the API |
| Web fetch (HTML, text, PDF) | Untrusted: any site can serve any bytes | Page text, page images, links, redirects |
| Search and scholarly providers (Tavily, arXiv, OpenAlex, Crossref, Semantic Scholar, GitHub) | Semi-trusted: honest in practice, but their snippets are third-party text | Titles, snippets, URLs, metadata |
| Model replies | Untrusted until validated | Structured JSON, verdicts, drafted text |
| Gap-set source drafting (development script) | Untrusted: fetched pages | Page text fed to a strong model |
| Local files: dataset downloads, page store | Trusted as stored, but checked on read | Benchmark data, rendered page images |

## Assets at risk, by entry point

### 1. HTTP API

Mitigations:

- Every route except `/v1/health` requires `X-API-Key` when keys are configured. The check is constant-time (`hmac.compare_digest`) and never echoes the key (`api/security.py`). Keys must be at least 32 characters (`settings.py`). Production refuses to start without `API_KEYS` (`api/composition.py`).
- A test enumerates every route in the OpenAPI schema and asserts a refusal (`401`, or `429` once throttled) for a missing and for a wrong key (`tests/api/test_authorization.py`).
- Failed key checks are limited per client address: after `AUTH_FAILURES_PER_MINUTE` (10 a minute), a wrong key gets `429`. A correct key is never throttled by failures (`tests/api/test_security.py`).
- Rate limiting per key, or per client address in open mode. In open mode the key header is ignored, so a caller cannot open new buckets by changing it. The limiter lives in one process (`api/security.py`).
- Request body limit: a declared `Content-Length` is checked first, then the bytes actually read are counted, so chunked uploads are stopped too. The limit applies before the key check. Oversized requests get `413` (`api/security.py`). The question field has its own length limit (`QUERY_MAX_CHARS` in `api/schemas.py`).
- Interactive docs and the OpenAPI schema are off when keys are set (`/docs`, `/openapi.json` return `404`) (`api/app.py`).
- CORS allows only configured origins (`tests/api/test_security.py`).
- Closing a session purges only that session's investigations. A closed session takes no new questions. A session cannot be closed while a question runs: the close returns `409` (`api/sessions.py`).
- Investigation reads, traces, claims and exports need the `X-Session-ID` header, and it must name the investigation's own session. Otherwise they return `404` (`api/investigations.py`, `tests/api/test_authorization.py`).
- The review routes (`GET /investigations/{id}/review`, `POST /investigations/{id}/decisions`) need the same `X-Session-ID` check. A decision is checked against the pending review before anything changes: evidence must be a candidate the run found, and a selection or drop must name the claim under review. A refused decision changes nothing (`422`, or `409` when the run is not waiting) (`api/investigations.py`, `orchestration/decisions.py`, `tests/api/test_review_routes.py`).
- No human decision sets a verifier label or adds evidence the run did not find. A selected passage counts as support only with a `supports` verdict, and a dropped passage is never judged again (ADR 0018, `domain/review.py`, `tests/orchestration/test_review_pause.py`).
- Closing or expiring a session with a waiting run abandons the run: its spend so far is committed once and its rows are purged, so a decision after close is refused with `404` (`storage/session_repository.py`, `tests/api/test_review_routes.py`).
- The reviewer's search hint is capped at 200 characters. It is appended to the claim text, which the support judge neutralises like any claim text (`verification/relationship.py`, `domain/review.py`).
- Ids are UUIDs generated by the server. Investigation reads return `404` for unknown ids.

Residual risk:

- **Shared keys, no user identity.** Any valid key, with the session id of an investigation, reads that investigation and its evidence. Evidence is shared by all callers. The API is for one operator or one demo, not for multiple tenants.
- **Open mode.** With no keys configured, the API accepts every request. This is for local development only. Production refuses to start without keys.
- **Body limit in the application only.** The application stops a body at its limit, but the Caddy entry point in `docker/caddy/Caddyfile` does not cap body size yet. Add a proxy-level limit before a public deployment.
- **Rate limit and failed-key throttle are per process.** Several workers would each keep their own counts. The demo runs one process.
- **Any valid key with the session id can decide.** Decisions are traced with `actor: human`, the session id and the time, but there is no reviewer identity, because the API has no user accounts.
- **Waiting runs are not limited.** Nothing caps how many runs in one session can wait for a decision. Each waiting run keeps its session slot and its per-run reservation under the daily cap until it is decided, closed or expired.
- **The paused state is stored in the session schema.** The snapshot (claims, candidate evidence ids, excerpts, verdicts and trace) is kept in `session.investigations.review_snapshot` until the run ends, and goes with its session.
- - **Client address behind a proxy.** Open-mode rate limiting and the failed-key throttle use the socket address. Behind a reverse proxy every client may share one bucket. Keys avoid the rate-limit case when set, but not the throttle.
- **Session close and expiry run in separate processes.** The expiry command does not share the server's admission lock. Asking, closing and expiring all take the session row lock in the database (`SELECT ... FOR UPDATE`), and expiry re-checks idleness and running questions under that lock, so a question cannot be closed while it runs.

### 2. Web fetching and SSRF

The fetcher is the main path from the internet into the system.

Mitigations:

- Only `http` and `https` are allowed. Each host name is resolved, and every returned address must be a global address. Loopback, private, link-local and other special ranges are refused, including IPv4 addresses mapped in IPv6 (`ingestion/addresses.py`, `tests/ingestion/test_addresses.py`).
- Redirects are followed by hand, one hop at a time. The address check runs before every hop, including the robots.txt request (`ingestion/fetcher.py`, `tests/ingestion/test_fetcher.py`).
- robots.txt is respected per origin. A 5xx answer, a redirect or a network failure disallows everything. A 4xx answer allows everything (RFC 9309).
- Content types are limited to HTML, plain text, PDF and XHTML. The declared and the streamed size are both limited, and every request has a timeout.
- A fixed user agent identifies the fetcher. Requests to one host are spaced by a minimum interval.
- A host on the denylist is refused before it is resolved. The denylist is checked on every hop, and tests cover subdomains and look-alike names (`ingestion/denylist.py`, `tests/ingestion/test_denylist.py`).

Residual risk:

- **DNS rebinding.** The check resolves the host name, and the connection resolves it again. A name whose answer changes between the two can reach a private address. Closing this needs connecting to the checked address itself. Not done yet.
- **Denylist is empty.** The mechanism is in place (`ingestion/denylist.py`, checked before any lookup), but no host has been added yet. Each entry needs its reason and source in a comment.
- **Redirect and proxy environment.** The fetcher uses the environment's proxy settings, if any are set.

### 3. Untrusted text in model prompts (prompt injection)

Fetched pages, search snippets, source metadata and user questions all reach model prompts. A page can try to close a data block and give instructions.

Mitigations:

- Each untrusted value is wrapped in a named tag and the prompt says it is data. Values are passed through `llm/guards.py` first, which turns every opening or closing form of the tag into text. Text without the tag is unchanged, so normal prompts are byte-identical (and their replay cache keys do not change).
- Prompts that carry untrusted text, and the tags they use: relationship verifier (`claim`, `evidence`), source credibility (`source_type`, `origin`, `publisher`), answer drafting (`question`, `supported_claims`), decomposition and interpretation (`query`), visual reading (`question`), advisory sufficiency check (`query`, `claims`), gap-set drafting (`source`).
- Model replies are validated against a schema with `extra="forbid"`. A reply with an extra field, such as a verdict the schema does not ask for, is malformed and produces no verdict (`tests/agents/test_injection_guards.py`).
- Workers fetch only URLs that the search provider returned for the result, never URLs found in page text or snippets. A test checks that a snippet containing a metadata-service URL does not cause a fetch (`tests/security/test_injection_suite.py`).
- The verdict depends on the model reply and on the stored evidence. Hostile page text cannot set a verdict directly (`tests/security/test_injection_suite.py`).
- The tests in `tests/security/test_injection_suite.py` cover every prompt listed above with hostile payloads, including case changes, spaces inside tags and attribute quotes.

Residual risk:

- **Structural guards do not make a model immune.** A model can still be persuaded to write a wrong verdict that fits the schema. The defence is that a claim needs evidence, that citations are checked against stored evidence, and that the verifier is measured against labels (see the verifier results). Injection cannot make the system cite a source that was not stored.
- **Images.** Text inside a page image reaches the visual reader without a text tag. The reply is schema-checked, and the box must lie inside the image, but a crafted image can still produce a misleading reading.
- **Judge prompt.** The evaluation judge (`evaluation/judge.py`) puts the generated answer into its prompt without a tag. The judge prompt is not changed because changing it would change recorded results and the reproducibility check. The judge is used only for evaluation, not in the product. Its result is therefore open to manipulation by an answer written to fool it. The results limitations section records the judge's error; this injection path is not yet measured.
- **Injection tests are fixtures, not a benchmark.** They show that known payloads do not break the block structure. They do not measure how often a model is misled.

### 4. Evidence laundering and source independence

An attacker may publish several copies of one claim on different pages, to look corroborated.

Mitigations:

- Independence is counted by lineage key, not by URL: the DOI, the arXiv id or the normalised origin URL (`domain/independence.py`). Mirrors, preprint and paper pairs, and copies with the same origin count once (`tests/domain/test_independence.py`).
- A test checks that five paraphrased copies of one origin count as one independent source (`tests/security/test_injection_suite.py`).

Residual risk:

- **Copies on different origins are counted separately.** Two sites that publish the same text, with different origins, count as two sources. The system finds shared origins only through identifiers it can read. Paraphrase detection across origins is not done.

### 5. Model and spending abuse

Mitigations:

- Each investigation has a dollar, token, call and time budget, checked before and after each call (`domain/budget.py`, `llm/client.py`). Exceeding a limit raises and stops the run.
- Daily cap (`DAILY_COST_CAP_USD`, default 5.00 USD). Each run started in a UTC day reserves its per-run cap until it finishes; answered runs then count what they spent. A question that would pass the cap gets `429` (`domain/budget.py`, `api/service.py`, `tests/api/test_cost_caps.py`).
- The day's total lives in `persistent.daily_spend`, outside the session schema. Purging or expiring a session does not lower it, so closing a session cannot reopen spending that already counted (`storage/session_repository.py`, `tests/storage/test_day_commitment.py`).
- Each LLM call's spend is charged after the call, including a call that crosses a limit and a call that fails with malformed output. Spend is kept on the error and added to the run's total (`llm/client.py`, `domain/budget.py`).
- Kill switch (`KILL_SWITCH=true`). Every question gets `503` and no run starts (`api/investigations.py`).
- Model tiers are configured in one file, with fallbacks, so a cheap tier handles most calls (`llm/tiers.yaml`).
- Batch and replay caches avoid repeated paid calls.
- Logs record tier, model, tokens and cost per call (`llm/` and `tests/llm/test_llm_logging.py`).

Residual risk:

- **Caps hold for one process.** The admission check runs under a lock in one process. Several workers would each enforce the cap alone. The demo runs one process.
- **Demo limits are not yet set.** Separate demo limits (per-question budget, query length per demo session, rate limit) are planned for the demo mode.
- **A failed run is charged its full cap.** The service does not record what a failed run spent, so the cap counts it at the full per-run amount. This is conservative: a provider outage can use up the day's cap.
- **Spend outside the LLM gateway can be lost.** A worker that raises an error other than an LLM error loses the spend it made before the error. Search and fetch calls are counted by reservation before the call, so they are not lost, but their time is only counted per graph node.
- **The pre-call check uses tokens and calls.** Cost is checked after each call, so one call can overshoot the cost limit by its own price.
- A decision resumes the run with the spend it had so far, from the saved state, under the same caps. Search requests a reviewer makes count against `REVIEW_SEARCH_LIMIT` (`orchestration/decisions.py`).
- **Ledger starts empty on the migration.** Runs made before `daily_spend` existed are not added to it.
- **Cost depends on provider prices and the reconciliation script.** Prices in the configuration can drift from the provider's bill. The reconciliation script compares them by hand.

### 6. Secrets

Mitigations:

- Keys live only in the git-ignored `.env`. `.env.example` lists names and empty values.
- A pre-commit hook runs gitleaks before each commit (`.pre-commit-config.yaml`, `.gitleaks.toml`). CI runs the same gitleaks version over the full git history, in the `secrets` job.
- The full git history was scanned for secrets with no findings. The scan report is kept with the project notes, not in the repository.
- The search key is held as `SecretStr`. Tests check that the API does not echo a submitted key.

Residual risk:

- **Process memory and logs.** Keys are held as plain strings in some settings fields (`api_keys`). Nothing logs them, but a debugger or a traceback printed with local variables could expose them.
- **Demo keys.** The demo host holds keys with low limits. A compromised host exposes those keys, so rotate them after any host compromise.

### 7. Database

Mitigations:

- All queries go through SQLAlchemy with bound parameters. No query is built from request text.
- Two schemas separate the persistent knowledge base from session data. Purging a session removes only the `session` schema rows (`tests/storage/test_session_repository.py`).
- Follow-up reuse reads only the verdicts of the same session (`storage/session_repository.py`, `prior_verdicts`).

Residual risk:

- **Single database user.** The application uses one account for both schemas. A bug in one query could reach the other schema.
- **No row-level access control.** Access control is at the API level only.

### 8. Page images and exports

Mitigations:

- The page store resolves every requested path and refuses any that leave its root. Symbolic links are followed before the check (`ingestion/page_store.py`).
- An image is served only for evidence whose stored location matches a stored file (`api/reading.py`).
- Exports carry the stored text as data. The export format is JSON or Markdown.

Residual risk:

- **Exported Markdown contains page text.** A reader that renders the Markdown as HTML could run markup from a page. Renderers must escape it.

### 9. Supply chain

Mitigations:

- Dependencies are locked (`uv.lock`) and CI installs them with `--locked`.
- CI audits the packages the CPU image ships (the `app` and `ml` groups, without the CUDA wheels) with pip-audit. The same job checks their licences against the policy in ADR 0014 (`scripts/check_licences.py`). It fails on a GPL or AGPL component or on an unreviewed licence (`.github/workflows/ci.yml`, job `supply-chain`).
- Dependabot watches dependencies, and CI actions are pinned to commit SHAs.

Residual risk:

- **Six advisories in three packages are accepted.** The shipped set has advisories with no fixed release that the lock can take: `orjson` 3.13.0 (PYSEC-2026-4403 to 4406), `pillow` 13.0.0 (CVE-2026-137940) and `transformers` 5.24.1 (CVE-2026-145808, fixed in 5.25.0, which needs a newer `huggingface-hub` than the lock allows). Each is listed with its reason in the workflow. The exposure is limited: `orjson` is reached through a metrics library that reads only the project's own data, `pillow` is reached through Gradio and matplotlib but not through the crafted-TIFF path, and `transformers` is reached through the ml group. These are accepted risks, to be reviewed when fixes exist.
- **Licence check reads metadata.** A package that declares a permissive licence but ships copyleft code would pass.
- **Development tools are not audited.** The `dev` group is outside the shipped set and no CI job audits it.

### 10. Transport and the public demo

Residual risk:

- **Plain HTTP inside the host.** TLS is terminated by Caddy in the self-hosted stack (`compose.prod.yaml`). The application itself does not serve TLS.
- **Abuse of a public endpoint.** Rate limits and demo caps reduce, but do not remove, the chance of misuse. The live demo can be switched off, and the replay demo does not call any model or search API.

## Summary of open items

| Item | Effect | Planned response |
|---|---|---|
| Shared API keys, no user identity | No isolation between callers | Keep the single-operator model; add accounts only if the project needs them |
| Denylist has no entries | No host is blocked by terms yet | Add entries with their reasons |
| Caps are per process | Several workers would each enforce the cap | Share the count in the database if the API scales out |
| Demo limits | Public demo can use the full daily cap per run | Demo mode (planned) |
| DNS rebinding | A changed DNS answer can reach a private address | Connect to the checked address |
| Copies on different origins | Corroboration is overstated for copied text | Document as a limit; no fix planned |
| Judge prompt not tagged | Evaluation results can be manipulated by a crafted answer | Keep prompt for reproducibility; disclosed in limitations |
| Agent and PaperQA answers report no model | The judge's provider check cannot run for them | Report the model from the agent loop |
| Session close races expiry across processes | A question started at the same moment can outlive its close | Session row lock and locked re-check in the database |
| Accepted advisories (orjson, pillow, transformers) | Known CVEs without a fix that the lock can take | Review when fixes are released |
