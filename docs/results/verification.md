# Verification results: B3 against B2 (phase 7)

Method: ViDoRe V3 finance_en dev, 100 questions, seed 1 (the same questions as the retrieval and B0 runs). Both variants use the B2 full hybrid retriever (keyword + dense, RRF, reranker) with k = 5. Runs use `python -m substantiate.evaluation.verified_rag_bench`.

- **Generator**: `anthropic/claude-haiku-5-5`, strong tier, 2048 output tokens.
- **Judge**: `openai/gpt-6-luna`, pinned (`JUDGE_MODEL`), compares each answer with the gold answer.
- **Verifier**: `openai/gpt-6-luna`, the shipped cheap tier (ADR 0012, `docs/results/verifier.md`). It is used for B3's passage verdicts and for the entailment checks of both variants. A second run used `anthropic/claude-haiku-5-5` as the verifier, and it is reported as a sensitivity check.
- **Data**: B2's answers and judge verdicts are the same in both runs (copied, not regenerated), so the runs differ only in the verifier. Raw output: `data/runs/final-tier/` (primary) and `data/runs/verified-rag-dev.*` (Haiku verifier). Both are git-ignored.
- **Spend**: about $0.22 for the primary run (matches `spent_usd` in its JSON). About $0.41 for the Haiku run, as first reported; the Haiku run's JSON records `spent_usd` 0.0473 and its per-record costs sum to about $0.20, so the $0.41 figure is not reconciled. Intervals are 95% bootstrap CIs over questions (`evaluation/bootstrap.py`), and paired differences use the same questions.

## Definitions

- **Accuracy**: judge verdict `correct` over the 100 questions. An abstention is incorrect.
- **Citation precision**: share of the passages given to the answerer that sit on a gold page. No model call. B2 does not emit citation markers, so its "cited" passages are the five it was given. B3's are the passages it kept. Measured over answered questions that have gold pages.
- **Unsupported, per passage**: the verifier checks the answer body against each given passage. *Strict* counts a passage as unsupported unless the verdict is `supported`. *Lenient* also counts `partially_supported` as supported.
- **Answer has a supporting passage**: at least one given passage supports the answer body. This is answer-level, because a correct answer often draws on several passages.

## Primary results (verifier: gpt-6-luna)

| Measure | B2 | B3 |
|---|---|---|
| Accuracy (judge, 95% CI) | 0.310 (0.220 to 0.400) | 0.300 (0.210 to 0.390) |
| Answered / abstained | 100 / 0 | 72 / 28 |
| Passages given per answer | 5.00 | 2.49 |
| Citation precision (on gold page) | 0.340 (0.286 to 0.398) | 0.519 (0.429 to 0.613) |
| Unsupported per passage, strict | 0.910 (0.884 to 0.934) | 0.678 (0.584 to 0.769) |
| Unsupported per passage, lenient | 0.450 (0.396 to 0.504) | 0.102 (0.059 to 0.149) |
| Answer has a supporting passage, strict | 0.390 (0.290 to 0.490) | 0.458 (0.347 to 0.569) |
| Answer has a supporting passage, lenient | 1.000 | 1.000 |
| Verifier calls failed (of checks) | 0 of 500 | 0 of 179 |

Paired accuracy difference, B3 minus B2: **-0.01 (95% CI -0.06 to +0.03)**.

## Sensitivity: verifier claude-haiku-5-5

B2's answers and verdicts are unchanged. Only the verifier differs.

| Measure | B2 | B3 |
|---|---|---|
| Accuracy (judge, 95% CI) | 0.310 (0.220 to 0.400) | 0.260 (0.180 to 0.340) |
| Abstained | 0 | 28 |
| Citation precision (on gold page) | 0.340 | 0.610 (0.521 to 0.701) |
| Unsupported per passage, strict | 0.934 (0.910 to 0.954) | 0.765 (0.669 to 0.851) |
| Unsupported per passage, lenient | 0.530 (0.474 to 0.586) | 0.167 (0.106 to 0.237) |
| Answer has a supporting passage, strict | 0.300 (0.210 to 0.400) | 0.310 (0.211 to 0.423) |
| Verifier calls failed (of checks) | 3 of 500 | 5 of 177 |

Paired accuracy difference, B3 minus B2: **-0.05 (95% CI -0.12 to +0.02)**.

The verifier changed the B2 entailment figures, and B3's figures, so each run must be read with its own verifier. Haiku failed on 3 to 5 checks per variant; gpt-6-luna failed on none.

## What the numbers say

1. **No accuracy difference.** Both intervals include zero under either verifier, and the paired difference is -0.01 with gpt-6-luna and -0.05 with Haiku. Filtering passages did not cost measurable accuracy with the shipped verifier, but the 28 abstentions mean B3 answers fewer questions.
2. **Citation precision is higher for B3 with the shipped verifier** (0.519 against 0.340, intervals do not overlap). B3 keeps passages whose verdicts say they support the question, so more of them sit on gold pages.
3. **Per-passage unsupported rates are lower for B3, but this is partly circular.** B3 selects its passages with a verifier, and the same verifier family then scores the per-passage check. The reduction is therefore not independent evidence that B3's answers are better supported. Treat it as a measure of what the verifier agrees with.
4. **Answer-level support is not clearly different.** Strict support is 0.458 for B3 and 0.390 for B2, with overlapping intervals. Lenient support is 1.000 for both, so the lenient reading does not separate the variants at all.
5. **B3's "Verified" label overstates support.** B3 labels each answer from its question-level verdicts. With gpt-6-luna, 9 of the 26 answers labelled "Verified: every claim is supported by primary evidence" have no passage that the verifier rates as strictly supporting the answer body. With Haiku, the figure was 6 of 19. The label certifies that passages support the *question*, not each claim in the answer. Claim-level verification needs decomposition, which is B4 (plan commit 156). Until then the label should not be read as a claim-level guarantee.

## Limits

- **One dataset, 100 questions.** Intervals are wide. No accuracy difference is resolved.
- **Question as claim.** B3 verifies each passage against the question, because the plan specifies a per-passage verdict and no decomposition. A question is a weak claim, so the verifier often finds nothing supporting. That explains most of the 28 abstentions. It is a design limit, not a tuned result.
- **Circularity.** See finding 3. The per-passage metrics are not an independent check of answer quality.
- **Lenient reading saturated.** With gpt-6-luna every answer has a lenient-supporting passage, so that reading carries no information on this run.
- **Verifier not validated on this task.** Its calibration on the labelled sets is in `docs/results/verifier.md`. That calibration uses SciClaimEval, SciFact and SciVer, not ViDoRe, so nothing here measures the verifier against human judgement on financial documents.
- **Shared model family.** In the primary run the judge and the verifier are both `openai/gpt-6-luna`, so the verifier may agree with the judge for reasons unrelated to correctness. In the Haiku-verifier run the verifier is the same model as the generator. Neither run uses a judge or verifier from a third family, so this bias is not measured here.
- **Judge not re-audited.** The judge is pinned and was checked earlier (`docs/results/judge.md`). Its verdicts on these answers were not re-audited.
- **Page-level gold.** A passage counts as correct when it sits on a gold page, not when it supports the answer.
