# Use LiteLLM behind our own LLMClient interface

## Context and Problem Statement

The system calls hosted models from several providers. Architecture section 7 names Anthropic, OpenAI, Gemini, DeepSeek and DeepInfra. It needs structured output, cost per call, fallback when a provider fails, and a per-investigation budget. This decision sets how every model call in `src/` is made, so it is hard to reverse. It covers only the `llm` module. Search APIs, local embedding and reranker models, and the PaperQA2 baseline are decided elsewhere.

## Considered Options

* LiteLLM behind our own `LLMClient` interface, with budgets, retries, record and replay and tier mapping in our code
* Our own thin adapter over the provider SDKs, with no third-party gateway
* LiteLLM called directly from the rest of the code, with no interface

## Decision Outcome

Chosen option: "LiteLLM behind our own `LLMClient` interface", because it gives one call format, router fallback and per-response cost from a maintained library, and the interface keeps it replaceable. Budget enforcement stays in our code, because LiteLLM's budget feature cannot serve as the per-investigation cap (see Evidence).

Evidence was gathered with the spikes on LiteLLM 1.112.3, the version pinned in `uv.lock`:

* **Provider call format:** `spikes/llm_providers.py` (commit 23) sends one structured-output request each to `anthropic/...` and `openai/...` model names. The run was offline, with a fake response. The live run is deferred so that API spend waits until the system is tested for real. Its result is still open.
* **Cost:** in the offline run, `completion_cost` returned a price for both model names from LiteLLM's local price table. Live cost is not yet confirmed.
* **Structured output:** both model names are marked `supports_response_schema` in LiteLLM's cost map. Validation of live output is not yet run.
* **Fallback:** `spikes/litellm_fallback_budget.py` (commit 24, offline with mocks). A Router `fallbacks` entry answered a rate-limit error and a context-length error from a backup deployment. With no fallback configured, the error reached the caller. The Router retries twice by default, so production code must set the retry count on purpose.
* **Budget:** `litellm.max_budget` compares one process-wide counter (`litellm._current_cost`) with the cap before each call. The source adds each call's cost to that counter after the call finishes. The check is reactive: a call that starts under the cap can end over it, and later calls are then refused. The counter is shared by the whole process, so it cannot cap one investigation. `BudgetManager` keeps its state in `user_cost.json` in local mode or in a remote service in hosted mode, so it does not fit either. Budgets in LiteLLM's documentation belong to its proxy server, which this project does not use.

Option 2 was rejected for now. A thin adapter would need its own request mapping for each provider, its own error classification, fallback logic and a price table that goes stale. That is more code to test and maintain, and it is not justified by the two providers in use. The adapter stays available if LiteLLM later fails a demonstrated need.

Option 3 was rejected because it lets domain and orchestration code import LiteLLM. Architecture section 3 forbids that, and commit 61 adds an import-linter contract (`only llm imports litellm`) to enforce it.

### Consequences

* Good, because one call format covers the providers in use, and fallback and per-response cost come from a maintained library.
* Good, because budgets, retries, caching and tier mapping stay in this repository, where tests can use the fake client from commit 60.
* Good, because replacing LiteLLM means changing only the `llm` module.
* Bad, because LiteLLM is a large dependency that releases often. Each upgrade means rerunning spikes 23 and 24 before the pin changes.
* Bad, because LiteLLM's global settings (`litellm.max_budget`, `litellm._current_cost`, `litellm.num_retries`) are process-wide. Our code must not depend on them. Spike 24 reads and writes `_current_cost` directly, and that is a test-only shortcut.
* Bad, because the live behaviour of cost reporting and output validation is not yet verified. This record is provisional on those two points until the live run from commit 23 is recorded in `spikes/README.md`.
* Follow-up: commit 61 adds the import-linter contract. Commit 63 adds our own budget check before each call, using an estimate, and records the actual cost from `completion_cost` after it. If the choice changes, a new record supersedes this one.
