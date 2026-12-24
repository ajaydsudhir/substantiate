# Judge calibration

Judge: `openai/gpt-6-luna`, prompt `judge-v1`, pinned (`JUDGE_MODEL` in
`src/substantiate/evaluation/judge.py`). The generator is `anthropic/claude-haiku-5-5`,
so the judge is from another provider, as the judge requires.

## Labelled set: substitute for the 50 hand labels

The plan calls for 50 answers labelled by hand. No hand labels exist yet, so this
run uses the human-labelled set `DataRobot-Research/judge-eval` (MIT, 806 labelled
rows, train split). A seeded subset of 50 is drawn (`seed=1`, 28 correct and 22
incorrect in the subset). The label used is `Human Passing` (1.0 or 0.0).

Caveats:
- The annotation protocol and annotators are not documented on the dataset card.
- The model that wrote the candidate answers is not documented.
- The domain is short factual QA, not ViDoRe finance. This does not test the judge
  on long, multi-page grounded answers.
- 50 items is a small sample.

## Result

Run: `uv run python -m substantiate.evaluation.calibration`, output
`data/runs/judge-calibration.json` (git-ignored).

| Measure | Value |
|---|---|
| Items | 50 |
| Agreement with human label | 0.96 (48/50), 95% Wilson interval 0.87 to 0.99 |
| Cohen's kappa | 0.92 |
| Macro-F1 | 0.96 |
| Cost | $0.0027, 14,673 tokens |

Confusion matrix (rows: human label, columns: judge verdict):

| Human \ Judge | correct | incorrect |
|---|---|---|
| correct | 26 | 2 |
| incorrect | 0 | 22 |

The judge made no false "correct" verdicts. Its two errors were strict misses on
answers humans marked correct (false negatives).

## Limits

This is agreement on a substitute set, not on the ViDoRe answers that B0 is graded
on. The judge's agreement on B0 answers is unmeasured, so B0 accuracy should be read
with that limit.

Deviation from plan step 84 (accepted in the phase 0 to 11 review): the step asks for
50 hand labels on our own answers. The substitute set above is used instead, and the
step is ticked with this deviation stated. Hand labels on B0 answers are not planned.
The judge's agreement on B0 answers therefore stays unmeasured, and this set is not
evidence about B0 answers.
