# Verifier calibration and model comparison (phase 7)

Method: the relationship verifier (`verify-v1`, `src/substantiate/verification/relationship.py`) classifies claim-evidence pairs from three labelled sets: SciClaimEval task 1, SciVer valset and SciFact dev. Gold labels map to `supports` and `contradicts` only (ADR 0007). Image-only pairs are skipped and counted, not scored. A pair the verifier fails on counts as wrong for accuracy and as an unmatched prediction for F1, so failures are never dropped. Results are per dataset and never pooled. Intervals are 95% percentile bootstraps (`evaluation/bootstrap.py`, seed 0 for calibration, seed 1 for comparison).

Runs: `python -m substantiate.verification.calibration` and `python -m substantiate.verification.comparison`. Raw output is in `data/runs/verifier-*.json` (git-ignored).

## 1. Calibration on the full sets, two verifiers

| Dataset | Verifier | Scored | Skipped (image only) | Failed | Macro-F1 (95% CI) | Accuracy (95% CI) |
|---|---|---|---|---|---|---|
| SciClaimEval task 1 | claude-haiku-5-5 | 469 | 258 | 1 | 0.707 (0.666 to 0.744) | 0.574 (0.527 to 0.618) |
| SciClaimEval task 1 | **gpt-6-luna (shipped cheap tier)** | 469 | 258 | 0 | 0.683 (0.640 to 0.719) | 0.537 (0.490 to 0.580) |
| SciFact dev | claude-haiku-5-5 | 338 | 0 | 0 | 0.732 (0.691 to 0.772) | 0.559 (0.509 to 0.612) |
| SciFact dev | **gpt-6-luna (shipped cheap tier)** | 338 | 0 | 0 | 0.710 (0.661 to 0.750) | 0.533 (0.476 to 0.583) |
| SciVer valset | claude-haiku-5-5 | 291 | 709 | 0 | 0.641 (0.586 to 0.694) | 0.526 (0.471 to 0.584) |
| SciVer valset | **gpt-6-luna (shipped cheap tier)** | 291 | 709 | 0 | 0.552 (0.493 to 0.607) | 0.402 (0.347 to 0.457) |
| MuSciClaims test | either | **0** | 1010 | 0 | not defined | not defined |

Lossy pairs (edited-copy contradictions, ADR 0007): SciClaimEval 226 of 469, SciVer 151 of 291. Scores on these pairs are reported with the lossy flag; they are not separated out.

MuSciClaims has figure-only evidence, so the text verifier cannot score any of its pairs. The row is reported to show the skip, not a result. Its loader exists for a future figure verifier (commit 128).

Cost: haiku $0.67 and gpt-6-luna $0.44, both including retries.

### Confusion matrices, shipped verifier (gpt-6-luna), full sets

Rows are gold, columns are predicted. Empty cells are omitted.

| Gold | Predicted | SciClaimEval | SciFact | SciVer |
|---|---|---|---|---|
| supports | supports | 134 | 93 | 51 |
| supports | partially supports | 93 | 86 | 64 |
| supports | contradicts | 6 | 3 | 5 |
| supports | insufficient | 10 | 24 | 19 |
| supports | does not address | 0 | 1 | 1 |
| supports | contextualizes | 0 | 9 | 0 |
| contradicts | contradicts | 118 | 87 | 66 |
| contradicts | partially supports | 81 | 7 | 47 |
| contradicts | supports | 11 | 1 | 9 |
| contradicts | insufficient | 16 | 21 | 25 |
| contradicts | does not address | 0 | 1 | 4 |
| contradicts | contextualizes | 0 | 5 | 0 |

The haiku matrices are in `data/runs/verifier-calibration.json`.

The main pattern is that many gold `supports` pairs are predicted `partially supports`. On SciClaimEval that is 93 of 243 gold-supports pairs for gpt-6-luna and 100 of 243 for haiku. Strictness drives this, which is why both readings are reported below.

## 2. Comparison on a seeded sample (70 pairs per dataset, seed 1)

The comparison scored a seeded 70-pair sample from each dataset, with the same prompt and two candidates. It is a cheaper, smaller view of the same question, and the tier rule was applied to it as well as to the full sets (ADR 0012).

| Dataset | Model | Scored | Failed | Macro-F1 (95% CI) | Accuracy (95% CI) | Supported, strict | Supported, lenient |
|---|---|---|---|---|---|---|---|
| SciClaimEval task 1 | claude-haiku-5-5 | 70 | 0 | 0.773 (0.673 to 0.855) | 0.671 | 0.300 | 0.514 |
| SciClaimEval task 1 | gpt-6-luna | 70 | 0 | 0.740 (0.633 to 0.828) | 0.629 | 0.386 | 0.643 |
| SciFact dev | claude-haiku-5-5 | 70 | 0 | 0.740 (0.643 to 0.820) | 0.557 | 0.286 | 0.557 |
| SciFact dev | gpt-6-luna | 70 | 0 | 0.733 (0.632 to 0.820) | 0.557 | 0.314 | 0.600 |
| SciVer valset | claude-haiku-5-5 | 70 | 0 | 0.552 (0.433 to 0.656) | 0.514 | 0.071 | 0.386 |
| SciVer valset | gpt-6-luna | 70 | 0 | 0.520 (0.387 to 0.639) | 0.386 | 0.200 | 0.629 |

Cost for 210 pairs: haiku $0.130, gpt-6-luna $0.096 (at list price; the batch discount is not applied).

Mean latency per call, one call at a time: haiku 2.41 s, gpt-6-luna 2.35 s. Haiku made 211 calls for 210 pairs; the run did not record why, so the extra call is unexplained. gpt-6-luna made 210. These are synchronous figures, not throughput.

Per-dataset accuracy CIs are in `data/runs/verifier-comparison.json`.

### Strictness sensitivity

"Supported, strict" counts only `supports` as supported. "Supported, lenient" also counts `partially supports`. The gap between them is the effect of the reading alone, and it is large: on SciVer for gpt-6-luna it is 0.200 against 0.629. Any unsupported-citation rate built on this verifier must name the reading. The ADR 0012 decision does not depend on the reading, because it is taken on macro-F1.

## 3. Decision

The rule in ADR 0012 was fixed before these runs. Applied to the full-set calibration:

1. No model fails structured output on more than 5 percent of pairs. Haiku failed on 1 of 469 SciClaimEval pairs and none elsewhere. gpt-6-luna failed on none.
2. gpt-6-luna has the lower cost, and its macro-F1 interval overlaps the best model's on all three datasets. Haiku has the higher point estimate on all three. The SciVer overlap is thin (0.607 against 0.586), and that is the most fragile part of the decision. The SciVer gap is also larger on the full set than on the 70-pair sample. The rule allows the cheaper model, and the margin is narrow enough that a larger SciVer sample could change it.
3. The strong tier stays claude-haiku-5-5, which has the highest mean macro-F1 (0.693 against 0.648 across the three sets).

So `tiers.yaml` sets cheap to `openai/gpt-6-luna`. The B3 bench was run with both verifiers; see `docs/results/verification.md`.

## 4. Limits

- **Binary gold labels.** SciClaimEval, SciVer and SciFact give only supports and contradicts. The verifier's `partially supports`, `contextualizes`, `does not address` and `insufficient information` answers have no ground truth here, so they count as errors whatever they mean. Macro-F1 is over the two gold labels.
- **Image evidence unmeasured.** SciVer (709 pairs) and SciClaimEval (258 pairs) have image-only evidence that the text verifier skips. The results cover table and text evidence only.
- **Label looseness.** Earlier inspection found SciFact labels loose: a claim can name a fact the cited sentences do not contain (ADR 0007 notes). Some of the errors above are label errors.
- **Two candidates, not four or five.** The plan asked for four or five. Only Anthropic and OpenAI keys are set, so Gemini and DeepInfra candidates were not run.
- **Synchronous, not batch.** The plan asked for the batch path. The comparison called the models one request at a time, at full price. The batch helper covers OpenAI only, and the discount is not verified (`llm/batch.py`).
- **Prompt and reading fixed.** One prompt (`verify-v1`) and two readings were used. Prompt sensitivity was not measured.
- **Discarded runs.** An earlier pass set the verifier's output cap to 512 tokens. About a third of Haiku's replies failed to parse at that cap (30 of 30 parsed at 2,048), so those runs were discarded and rerun at 2,048. A separate first calibration stopped at a token cap after about 600 calls and was rerun with the USD cap binding. Those discarded runs cost about $0.6 and are not reported above.
