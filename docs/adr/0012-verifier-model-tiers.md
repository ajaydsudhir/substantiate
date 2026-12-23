# Verifier model tiers: cheap is openai/gpt-6-luna, strong stays anthropic/claude-haiku-5-5

## Context and Problem Statement

The verifier (phase 7) classifies claim-evidence pairs in the cheap tier, and escalates disagreements to the strong tier (commit 138). Architecture section 7 gave starting models. Commit 140 compared candidate verifier models on labelled pairs, with cost, latency and failures measured. This record fixes how the tier assignment is chosen from that comparison, and records the result. It does not cover the vision tier (ADR 0008) or the datasets (ADR 0007).

## Considered Options

* Choose the models now from the architecture section 7 list, then confirm later
* Choose the models from the comparison by a rule fixed in advance, and keep the starting tiers until it runs
* Use the strong tier for every verdict, with no cheap tier

## Decision Outcome

Chosen option: "Choose from the comparison by a rule fixed in advance". The rule was written before the comparison ran, so the choice cannot be read to fit a preferred model.

The rule, applied to the calibration sets (SciClaimEval task 1, SciVer valset, SciFact dev; ADR 0007):

1. Discard any model whose verdicts fail structured output on more than 5 percent of pairs.
2. Among the rest, the cheap tier is the lowest-cost model whose macro-F1 is within the 95 percent interval of the best model's macro-F1 on every dataset. Interval overlap, not a point difference, decides "within".
3. The strong tier is the best macro-F1 model among those that pass step 1, if it differs from the cheap tier.
4. Every reported figure names the verifier model, the prompt version and the strictness reading (`supported, strict` or `supported, lenient`; commit 140).

### Applied (comparison of 70 pairs per dataset, seed 1, prompt `verify-v1`)

| Step | Result |
|---|---|
| 1. Structured-output failures | claude-haiku-5-5: 0 of 210. gpt-6-luna: 0 of 210. Nothing discarded. |
| 2. Cheap tier | gpt-6-luna. Its macro-F1 interval overlaps the best model's on all three datasets (SciClaimEval, SciFact, SciVer). It costs less: $0.096 against $0.130 for the 210 pairs. |
| 3. Strong tier | claude-haiku-5-5. Highest mean macro-F1 across the three datasets (0.688 against 0.664), and it differs from the cheap tier. |

The shipped tiers are set in `src/substantiate/llm/tiers.yaml`: cheap is `openai/gpt-6-luna`, strong is unchanged, and vision keeps its starting choice. Full figures, both strictness readings and the calibration report are in `docs/results/verifier.md`.

Points the rule does not settle, recorded so they are not read as results:

* The intervals are wide. With 70 pairs per dataset, the cheap-tier choice is within noise. Haiku has the higher point estimate on every dataset.
* The comparison ran synchronously at full price, not through the batch helper. The cost figures are upper bounds.
* Only two candidates were run. The plan asked for four or five. Gemini and DeepInfra keys are not set.
* The B3 bench (`docs/results/verification.md`) was run twice: once with Haiku as verifier and once with gpt-6-luna, the shipped cheap tier. Both are reported.

### Consequences

* Good, because the rule was fixed before the numbers, so the choice is not tuned to the result.
* Good, because the cascade (commit 138) reuses the tiers, so a tier change is a configuration change.
* Good, because the Gemini cheap-tier starting point is gone. No Gemini key is needed for the cheap tier.
* Bad, because the calibration sets are binary: the verifier is measured on supports and contradicts only (ADR 0007). Partial and contextual verdicts have no ground truth here.
* Bad, because SciVer and SciClaimEval figure pairs are image-only and are not scored by the text verifier. The comparison therefore measures table and text evidence only.
* Bad, because the cheap tier is now a single model. Any provider outage on it fails every cheap-tier call, since there is no fallback in the list.
