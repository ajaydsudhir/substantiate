# Full results (step 274)

Run on the final code (after step 270). Review is off in every run, so all numbers are automatic. Raw outputs are in `data/runs/final-274/` (git-ignored). Each number below comes from the summary file named under it.

## Run and cost

Approved by the owner: USD 2.00 total (option A). Per-run caps below sum to 1.90. Recorded spend is about USD 0.99, summed from the summary files:

| Run | Folder | Cap USD | Spent USD |
|---|---|---|---|
| B0 closed-book, ViDoRe finance dev (100) | `b0/` | 0.10 | 0.0286 |
| B2 and B3, ViDoRe finance dev (100) | `b2-b3/verified-rag-dev.json` | 0.50 | 0.4051 |
| B3 to B6, ViDoRe finance dev (10) | `agents/agents-dev.summary.json` | 0.75 | 0.2622 |
| Evidence-first and B0, gap set (30) | `evidence-first-gapset/` | 0.25 | 0.1884 |
| Evidence-first and B0, SciFact dev (20) | `evidence-first-scifact/` | 0.10 | 0.0613 |
| Evidence-first and B0, HotpotQA, out-of-domain (20) | `evidence-first-hotpotqa/` | 0.10 | 0.0401 |

Reserve left unspent: about USD 1.01 of the 2.00 approval.

## Dev results: ViDoRe v3 finance, 100 questions (`b2-b3/verified-rag-dev.json`)

Intervals are the bootstrap intervals from the runner (seed 1).

| Variant | Accuracy (95% CI) | Answered / abstained | Citation precision (mean) | Answer with supporting passage, lenient (mean) |
|---|---|---|---|---|
| B0 closed-book (`b0/b0-dev.summary.json`) | 0.11 (0.06 to 0.17) | 100 / 0 | not defined | not defined |
| B2 hybrid RAG | 0.36 (0.27 to 0.45) | 100 / 0 | 0.34 | 0.95 |
| B3 hybrid plus verification | 0.27 (0.18 to 0.36) | 72 / 28 | 0.60 | 0.99 |

B3 minus B2 accuracy: −0.09, 95% CI −0.15 to −0.03.

Reading: on this set, verification lowers accuracy. B3 abstains on 28 questions, and those count as wrong. Its citation precision is higher than B2's (0.60 against 0.34), so the answers it gives are better supported. This is the trade the design intends; it does not show a gain in accuracy. Entailment checks: B2 500 (4 failed); B3 169 (1 failed).

B0 is the closed-book baseline. Its accuracy is low on this set and no citations can be checked.

## Ablation sample: ViDoRe finance, 10 questions (`agents/agents-dev.summary.json`)

The agent runs did not finish. Each variant had its own answer budget of USD 0.1312, and B4, B5 and B6 stopped after 5 answers. Their numbers below are on 5 questions and are not comparable to B3.

| Variant | Answered | Accuracy (n) | Stopped by budget |
|---|---|---|---|
| B3 | 10 of 10 | 0.20 (10) | no |
| B4 single agent | 5 of 10 | 0.40 (5) | yes |
| B5 orchestrator | 5 of 10 | 0.60 (5) | yes |
| B6 with contradiction node | 5 of 10 | 0.40 (5) | yes |

Aborted partial answers are in `agents/*.answers.aborted.jsonl`.

## Evidence-first against B0

Numbers come from the three evidence-first summary files. The earlier step-257 write-up is `docs/results/evidence_first.md`.

Gap set, 30 verified items, freshness rule on (730 days):

| Gold status | n | Evidence-first answer rate | Abstention | Citation pass | Unsupported sentences | Evidence-first mean cost USD | Mean seconds | B0 answer rate |
|---|---|---|---|---|---|---|---|---|
| insufficient | 10 | 0.80 | 0.20 | 1.00 | 0.00 | 0.0064 | 89.6 | 1.00 |
| limited | 18 | 1.00 | 0.00 | 1.00 | 0.00 | 0.0065 | 93.6 | 1.00 |
| outdated | 2 | 1.00 | 0.00 | 1.00 | 0.00 | 0.0020 | 28.0 | 1.00 |

Status agreement with gold is 0.00 for every group. This matches the earlier run in `docs/results/evidence_first.md`. Read it with the freshness rule in mind: the rule moves answers to `outdated`, and that is what the gold labels do not match. The rule-off sensitivity run was done in step 257 and is not repeated here.

SciFact dev, 20 claims: evidence-first answer rate 0.90, abstention 0.15, citation pass 1.00, unsupported sentences 0.00, mean cost USD 0.0029 per answer. B0 answer rate 0.95. No gold status exists, so no agreement is reported.

HotpotQA, 20 questions, out-of-domain: evidence-first answer F1 0.046 (95% CI 0.03 to 0.07) against B0 0.095 (0.06 to 0.13). Answer rate 0.90 against 1.00; citation pass 1.00; unsupported sentences 0.00. On this set the closed-book baseline scores higher on answer F1. The cause is not checked in this run.

## Not done in this run

- **Contradiction and temporal results** (plan step 274 scope): not run here. Step 257 and the earlier gap-set runs contain contradiction and freshness numbers; nothing new was produced.
- **Full ablations on the final code:** B4 to B6 have 5 answers each. The rule-off sensitivity run is not repeated.
- **Open-web recording with live search:** skipped, not approved. This is reported as a limitation.
- **Report tables (step 271):** not regenerated. `report_tables.py` reads the step-257 folder names, not `final-274/`. These tables are not updated.
- **Confidence intervals** for the gap set and HotpotQA status groups are not in the summary files, so they are not reported.

## Code change in this step

`src/substantiate/evaluation/b0.py`: `main` gained `--cap-usd` (required). It was hard-coded to the `Config` default of USD 5, which is above the approved total. This change should be committed on its own.
