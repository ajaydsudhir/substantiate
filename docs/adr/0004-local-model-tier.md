# Keep the local model tier, served by vLLM, as optional and gated by a bake-off

## Context and Problem Statement

The model tiers in architecture section 7 start with a local tier for query typing, snippet relevance and de-duplication. These are high-volume, low-stakes calls that do not need a hosted model. The question is whether a local model is worth its cost on the development laptop (RTX 4050, 6 GB VRAM, 16 GB RAM). This decision covers only the local generation model. The embedder and reranker are decided in commit 28, and the hosted tiers are decided by the bake-off in architecture section 7.

## Considered Options

* Keep the local tier: vLLM serves `Qwen/Qwen3-4B-AWQ` as an optional container, and the tier is kept only if the bake-off shows it is good enough
* Drop the local tier: all triage goes to the cheap hosted tier
* Keep the local tier as a fixed default: use it for triage without a bake-off

## Decision Outcome

Chosen option: "Keep the local tier, optional and gated by a bake-off", because the spike in commit 26 shows the model fits the laptop at the chosen context, and it removes API spend from the highest-volume calls. Whether it is good enough at those calls is not yet measured, so the tier stays behind a bake-off gate instead of becoming the default.

Evidence from spike 26 (`spikes/README.md`, section 26), measured on 2026-12-10 with one request at a time:

* **Fit:** `Qwen/Qwen3-4B-AWQ` at `--max-model-len 2048` and `--gpu-memory-utilization 0.80` uses 3965 MiB of 6141 MiB for the whole GPU. That figure includes the desktop's own use, so the model's share is smaller.
* **Context:** 4096 tokens failed at startup, because the KV cache needed 0.56 GiB and only 0.34 GiB was free. The engine reported 2496 tokens as the limit at this setting. The tier therefore serves 2048 tokens. Snippets longer than that must be cut or sent to the hosted tier.
* **Speed:** 61.2 to 61.8 tokens/s over five greedy runs of 252 tokens each, with about 4.1 s per run including prompt processing. This is one request at a time, so it is not a throughput figure.
* **Cost:** no API charge. Electricity and the GPU are the only costs.
* **Limits of the evidence:** the spike measured speed and memory only. It did not measure accuracy, structured-output failure rate, or behaviour under concurrent load.

Two constraints follow from the numbers. The engine reserves 0.80 of the GPU, about 4.9 GB, so the embedder and reranker cannot run beside it. Architecture section 7 already says they run at different times, so this matches the plan. Qwen3 also puts its reasoning in the reply because no reasoning parser is set. That reasoning uses the output budget and can break a short structured answer, so the bake-off must test with a limit that allows for it.

Option 2 was rejected for now. It would be simpler, but it sends the highest-volume calls to a paid API before any measurement shows the local model is not good enough.

Option 3 was rejected because it makes the local model the default before any accuracy evidence exists. This breaks the "evidence over assumptions" rule in the project guidance.

### Drop condition

The local tier is dropped, and vLLM is removed from the development setup, if any of these holds in the bake-off:

* On the triage tasks, its accuracy is below the cheap hosted tier by a margin the bake-off set in advance.
* Its structured output fails more often than the hosted tier on the same inputs.
* The inputs that need triage do not fit in 2048 tokens and cannot be cut without losing the relevance signal.

### Consequences

* Good, because the highest-volume calls can run without API spend, and offline.
* Good, because the fit and the context limit are measured, not assumed.
* Bad, because the local tier competes with the embedder and reranker for the same 6 GB GPU. They must run at different times.
* Bad, because the 2048-token limit rules out some inputs that the hosted tier handles.
* Bad, because the local model's quality is unknown until the bake-off. This record is provisional on that point.
* Follow-up: the bake-off (architecture section 7) must include the local model, with the same inputs and the same output limit as the hosted models. A later record supersedes this one if the drop condition holds.
