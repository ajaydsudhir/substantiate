# Use Gemini 2.5 Flash-Lite as the provisional vision model, to be confirmed by the paid comparison

## Context and Problem Statement

The vision tier reads tables, figures and charts for the multimodal worker (phase 8, commit 151) and for lazy figure descriptions at ingest (phase 5, commit 102). It must accept images, stay within the cheap tier's cost, and return structured output. This decision picks the starting vision model. It covers only figure, table and chart reading. It does not cover the parser (ADR 0006), the datasets (ADR 0007) or the verifier models (phase 7).

## Considered Options

* Gemini 2.5 Flash-Lite (`gemini/gemini-2.5-flash-lite` in LiteLLM)
* Qwen3-VL 8B Instruct, hosted on DeepInfra (`deepinfra/Qwen/Qwen3-VL-8B-Instruct`)
* Qwen3-VL run locally under vLLM: not considered, because the 6 GB GPU is already shared with the embedder and reranker (ADR 0004)

## Decision Outcome

Chosen option: "Gemini 2.5 Flash-Lite", provisionally, because it is the starting vision model in architecture section 7, it accepts image input, and it is the lowest-priced of the candidates in the sources checked. The choice is provisional because the accuracy comparison that would confirm it has not been run. That run needs API keys, and the project defers paid calls until the keys are added (plan section 4, deferred check D1).

Facts behind the choice, all read on 2026-12-13:

* Gemini 2.5 Flash-Lite: standard price $0.10 per 1M input tokens and $0.40 per 1M output tokens; batch $0.05 and $0.20. Image input is supported ([Google AI Studio pricing](https://aistudio.google.com/docs/pricing), [model page](https://aistudio.google.com/docs/models/gemini-2.5-flash-lite)). The model page was last updated in July 2025. LiteLLM's docs list only a preview id, so the `gemini/` id is checked again at the paid run.
* Qwen3-VL 8B Instruct: the id `Qwen/Qwen3-VL-8B-Instruct` is in DeepInfra's public model list. Its price in that list is about $0.18 input and $0.69 output per 1M tokens. The DeepInfra pricing page did not show this model, so the price is unverified and must be re-checked before the paid run.
* Qwen3-VL 235B was not chosen as the comparator, because the vision tier is meant to be cheap and the 8B model is the closer match to that. Its price was not compared.

### Drop condition

Replace this choice when deferred check D1 (plan section 4) is run and either:

* Qwen3-VL 8B scores more than 5 percentage points above Gemini 2.5 Flash-Lite on the chart and table claims, with the same budget, or
* Gemini 2.5 Flash-Lite has a structured-output failure rate above 5 percent on the 60 items, or
* a price check shows a different price that changes the order.

If one of these holds, supersede this record with a new ADR. Until D1 is run, this record stays provisional, and ingestion may not use the vision tier at scale (commit 102) before then.

### Consequences

* Good, because the project has one starting vision model with a stated price, image support and a named comparator.
* Good, because the record is honest about being provisional, so no later step treats the choice as measured.
* Bad, because the accuracy of the choice is not measured yet. Figure and table descriptions produced before D1 may need to be recomputed.
* Bad, because Gemini's free tier may use data for Google's products, so only public data may go through it (architecture section 7). Benchmark pages are public, and user-uploaded documents are not in scope for the MVP.
* Neutral, because the choice goes through the gateway (commit 59 onward), so changing the model is a configuration change, not a code change.
