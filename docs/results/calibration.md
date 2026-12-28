# Answer-confidence calibration on the gap set (step 258)

Status: **complete**. The table below is recomputed from the run records. Step 257 is complete (see `evidence_first.md`, including its dev-subset deviation). No percentage is shown anywhere in the API or UI: the UI shows the level name only (`app.js`, `confidence-value`). This file is the only place where confidence is tallied against gold.

## Method

- Confidence: rule v1 (step 242), computed by the pipeline for each answer. Not a model's self-rating.
- Source: the 30 evidence-first answers of the final run (`data/runs/evidence-first/evidence-first.details.jsonl`), on the verified gap set (`data/gapset/items.jsonl`).
- Gold: the `answer_status` of each item, as recorded in `data/gapset/items.jsonl` (the verified copy of `review.md`).
- Each cell counts items. Rows are confidence levels, columns are gold status. The gold status `contradictory` has no items in this set, so its column is omitted.

## Table

| Confidence | insufficient | limited | outdated | Total |
|---|---|---|---|---|
| high | 1 | 4 | 0 | 5 |
| medium | 6 | 13 | 0 | 19 |
| low | 0 | 1 | 0 | 1 |
| none | 3 | 0 | 2 | 5 |
| **total** | **10** | **18** | **2** | **30** |

Pipeline status by confidence level (same 30 items, from the run records):

| Confidence | outdated | contradictory | none | Total |
|---|---|---|---|---|
| high | 5 | 0 | 0 | 5 |
| medium | 19 | 0 | 0 | 19 |
| low | 0 | 1 | 0 | 1 |
| none | 0 | 2 | 3 | 5 |

Pipeline totals: `outdated` 24, `contradictory` 3, `none` 3.

## Reading the table

- Status agreement is 0 of 30, so no confidence level can be called well calibrated on this set. The `high` row contains 4 `limited` items and 1 `insufficient` item, and every high-confidence answer was labelled `outdated` by the pipeline. The `outdated` label comes from the 730-day freshness rule applied at 2026-12-26 (see `evidence_first.md`), so this table measures the freshness rule as much as the confidence rule.
- `none` contains the three `insufficient` items the pipeline left without support, and the two gold `outdated` items the pipeline labelled `contradictory`. Confidence `none` is assigned to answers with no supported claim, which is the intended meaning.
- With 30 items and one gold status that appears only twice, no per-level rate is reliable. Each cell is a count, not a rate.

## Consequence for the API and UI

No percentage is shown. The rule's levels (`high`, `medium`, `low`, `none`) are the only confidence values the system reports. A percentage needs a calibration run on a larger set, with the freshness question settled first.
