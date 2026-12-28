# Evidence-first pipeline vs closed-book B0 (step 257)

Status: **complete with recorded substitutions** (see Deviations). Review is off in every run, so all numbers are automatic.

Three runs, one per folder under `data/runs/`:

| Run | Folder | Questions | Freshness rule | Purpose |
|---|---|---|---|---|
| Gap set, production rule | `data/runs/evidence-first/` | 30 verified gap-set items | on (730 days) | main comparison |
| Gap set, rule disabled | `data/runs/evidence-first-nofresh/` | same 30 | off | sensitivity: separates the freshness artifact |
| SciFact dev subset | `data/runs/evidence-first-scifact/` | 20 dev claims with rationale | on (no dates, rule never applies) | second dataset, no gold status |

## Cost and cap

| Item | USD |
|---|---|
| Owner cap for step 257 (plan section 10) | 1.00 |
| Gap set, production rule: B0 (30) | 0.0038 |
| Gap set, production rule: evidence-first final (30) | 0.1635 |
| Gap set, production rule: evidence-first first attempt, superseded (30) | 0.1525 |
| Gap set, rule disabled: B0 + evidence-first (30) | 0.1312 |
| SciFact: B0 + evidence-first, pilot (3) and full (20) | 0.0700 |
| **Total recorded in the run folders** | **0.5209** |

Pilot cost, recorded before the full runs:
- Gap set, 10 items, both variants, cap USD 0.10: USD 0.054 (B0 0.0015, evidence-first 0.0526).
- SciFact, 3 items, both variants, cap USD 0.02: USD 0.0097.

Order of events: the gap-set full run started after its pilot was read, and before this file existed. The plan asks for the cap and pilot cost to be written first. They are written here after the fact, with the output files as the record.

The first gap-set full run was superseded because answer confidence was not stored per item, which step 258 needs. Evidence-first was re-run from the same code with that field added. B0 was not re-run. The superseded output is kept in `data/runs/evidence-first/superseded-run1/`.

## Setup

- **Gap set:** the 30 verified items (`data/gapset/items.jsonl`), answer date 2026-12-26. Knowledge base: the 18 snapshot abstracts (`data/raw/gapset/snapshots`). Every question searches all 18, not only its own gold sources. The refused Nature DOI is not in the base.
- **SciFact dev:** the first 20 dev claims in file order that have rationale. Knowledge base: all 5,183 documents in `corpus.jsonl`, each as title plus abstract. The documents have no dates. Claims are used as the user question. SciFact gives no gold answer and no status, so only retrieval-grounding measures apply.
- **Retrieval:** BM25 only (`Bm25Retriever`, k = 5). No dense model, reranker or web search. This simplifies the production hybrid retrieval.
- **Pipeline:** the production graph (`build_graph`), review off, contradiction node off, iteration limit 3. Tier cheap for pipeline stages, strong for drafting.
- **B0:** closed-book, one call per question, no retrieval.
- **Grading:** no model judge. The pipeline's own citation check is the only quality measure. B0 has no citations, so citation metrics do not apply to it.
- **Error handling:** a malformed model reply that still fails after the client's retries is recorded as status `error` (pipeline) or an empty answer (B0). It no longer stops the run. No pipeline item errored in any run. One B0 item on SciFact did (question id 115, "no valid ClosedBookAnswer after 3 attempts"). Its failed attempts are not charged, so their cost is missing from the totals.
- **Code:** `src/substantiate/evaluation/evidence_first.py`; tests in `tests/evaluation/test_evidence_first.py` (9 tests).

## Results: gap set, production freshness rule (n = 30)

| Gold status | n | Status agreement | Answer rate | Abstention | Citation pass share | Unsupported-sentence rate | Pipeline mean cost USD | Pipeline mean seconds | B0 answer rate | B0 mean seconds |
|---|---|---|---|---|---|---|---|---|---|---|
| insufficient | 10 | 0.00 | 0.70 | 0.30 | 1.00 (33 sentences) | 0.00 | 0.0056 | 76.3 | 1.00 | 1.71 |
| limited | 18 | 0.00 | 1.00 | 0.00 | 1.00 (64 sentences) | 0.00 | 0.0057 | 77.0 | 1.00 | 1.79 |
| outdated | 2 | 0.00 | 1.00 | 0.00 | 1.00 (2 sentences) | 0.00 | 0.0022 | 28.1 | 1.00 | 1.73 |
| **all** | **30** | **0.00** (CI 0.00 to 0.00) | **0.90** | **0.10** | **1.00** | **0.00** | **0.0055** | **73.5** | **1.00** | **1.76** |

Pipeline status distribution (gold, pipeline): `insufficient`/`outdated` 7, `insufficient`/`none` 3, `limited`/`outdated` 17, `limited`/`contradictory` 1, `outdated`/`contradictory` 2. Pipeline total: `outdated` 24, `contradictory` 3, `none` 3.

## Results: gap set, freshness rule disabled (n = 30)

| Gold status | n | Status agreement | Answer rate | Abstention | Citation pass share | Unsupported-sentence rate | Pipeline mean cost USD | Pipeline mean seconds |
|---|---|---|---|---|---|---|---|---|
| insufficient | 10 | 0.20 | 0.90 | 0.30 | 1.00 (22 sentences) | 0.00 | 0.0040 | 52.5 |
| limited | 18 | 0.72 | 0.94 | 0.11 | 1.00 (60 sentences) | 0.00 | 0.0046 | 62.8 |
| outdated | 2 | 0.00 | 1.00 | 0.00 | 1.00 (4 sentences) | 0.00 | 0.0021 | 28.5 |
| **all** | **30** | **0.50** (95% CI 0.33 to 0.67) | **0.93** | **0.17** | **1.00** | **0.00** | | |

Pipeline status distribution (gold, pipeline): `limited`/`limited` 13, `insufficient`/`limited` 6, `insufficient`/`insufficient` 2, `insufficient`/`none` 1, `insufficient`/`contradictory` 1, `limited`/`strong` 2, `limited`/`contradictory` 1, `limited`/`none` 1, `limited`/`insufficient` 1, `outdated`/`contradictory` 2.

### Reference baselines on the same 30 items

A trivial system that always outputs one status scores its share of the gold labels:
- always `limited`: 18/30 = **0.60**
- always `insufficient`: 10/30 = 0.33

The pipeline with the freshness rule disabled scores 0.50. **It is below the always-`limited` baseline.** This is the most important result in this file.

## Results: SciFact dev subset (n = 20)

| Measure | Pipeline | B0 |
|---|---|---|
| Answer rate | 0.95 | 0.95 (one malformed reply, recorded empty) |
| Abstention | 0.20 | not defined |
| Citation pass share | 1.00 (31 answer sentences) | not defined |
| Unsupported-sentence rate | 0.00 | not defined |
| Drafted share | 0.95 | not defined |
| Mean cost USD per answer | 0.0033 | 0.0002 |
| Mean seconds per answer | 40.8 | 3.2 |
| Status agreement | not defined (no gold status) | not defined |

Pipeline statuses: `limited` 16, `insufficient` 3, `none` 1. No bootstrap interval is reported, because there is no gold to score.

## What the numbers show

1. **The status comparison on the gap set is dominated by the freshness rule.** `orchestration/assess.py` sets `MAX_EVIDENCE_AGE_DAYS = 730` for every claim without a fixed end. The gap set is dated 2026-12-26 and its sources date from 2001 to 2024. With the rule on, 24 of 30 answers are `outdated`, and status agreement is 0.00. With the rule off, agreement is 0.50. The production rule is unchanged. This is a finding about how well the rule fits this set, not about evidence quality.
2. **With the rule off, the pipeline over-answers.** On the 10 `insufficient` items it gives an answer 9 times and matches gold 2 times. On the 18 `limited` items it says `limited` 13 times and `strong` 2 times. An always-`limited` system scores higher. This is the failure the evidence-first design is meant to prevent, and it shows at the status step (`domain/sufficiency.py`, `orchestration/assess.py`). It is the first item for the next iteration. This step does not fix it.
3. **Citation integrity held on every run.** The citation check passed for all 216 answer sentences across the three runs (99 with the rule on, 86 with it off, 31 on SciFact). The unsupported-sentence rate was 0.00 everywhere. This shows the gate ran and passed. It does not show that the cited text is true, because no judge checked the truth.
4. **Cost and latency.** The pipeline costs about USD 0.003 to 0.006 per answer and takes 30 to 80 seconds with BM25 retrieval. B0 costs about USD 0.0002 per answer and takes about 2 seconds, roughly 20 times less on each measure. A real deployment would need a faster retrieval and drafting path.

## Deviations from the plan (owner to confirm)

- **Dev subsets:** the plan says "dev subsets". The first candidate was ViDoRe finance dev (step 252). It is not run. Its items are page images, and the evidence-first harness has no visual retrieval: `NoVisualWorker` returns nothing. Running it would measure a missing capability, not the pipeline. SciFact dev (20 claims) was used instead, because it is text, local, and needs no database. ViDoRe can be run later, once the multimodal path exists.
- **Pilot size:** the plan asks for a 10-question pilot. The gap set had a 10-item pilot. SciFact had a 3-item pilot, to limit spend on a new dataset.
- **Dataset count:** the gap set plus one dev subset, not several subsets. Other dev datasets (HotpotQA, WikiContradict, FreshQA, QASPER) do not come as a single searchable corpus in this repo, so they were not added.

## Limitations

- **No correctness grading.** Neither variant is graded for whether its answer is true. The plan's metric list does not include it. The gap set has gold answers, so a judge could add it later. It would need its own cost and a judge from a different provider (`evaluation/judge.py`).
- **BM25 only.** The production hybrid retrieval (dense plus reranker) was not used. Results may change with it.
- **Abstract-only evidence** (see `data/gapset/DATASHEET.md`).
- **Sample size.** 30 gap-set items and 20 SciFact claims. The interval on status agreement is wide. Differences of a few items are not meaningful.
- **Cost of failed calls is not counted** (malformed replies, see Setup).
- **Freshness.** The production rule dominates the gap-set status result (see above). The rule-off run is a sensitivity check, not a replacement.

## Decisions taken

1. Production freshness rule: unchanged. Reported both ways.
2. ViDoRe excluded from this step, for the reason above. Recorded as a deviation.
3. No judge-based correctness in this step. The owner can approve it as a later paid step.
4. Malformed model replies are recorded, not fatal. The shared runner (`evaluation/runner.py`) is unchanged; the handling is in the two evidence-first wrappers.
