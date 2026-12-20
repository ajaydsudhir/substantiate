# B0 closed-book baseline: dev results

B0 answers each question from the model's own knowledge, with no retrieval and no
evidence in the prompt (`ClosedBookVariant`, `src/substantiate/evaluation/baselines.py`).
It is the floor that every RAG variant must beat.

## Setup

| Item | Value |
|---|---|
| Dataset | ViDoRe V3, finance (`vidore/vidore_v3_finance_en`, queries split) |
| Questions | 1,854 in the set; 100 sampled, `seed=1` |
| Generator | `anthropic/claude-haiku-5-5` (strong tier, first in the list) |
| Generator prompt | `B0_PROMPT` in `baselines.py`: short English answer, at most two sentences |
| Judge | `openai/gpt-6-luna`, prompt `judge-v1` (see [judge.md](judge.md)) |
| Interval | Bootstrap of the mean, 2,000 resamples, 95%, `seed=1` |
| Budget cap | $5, 2,000,000 tokens, 1,000 calls, 7,200 s (cap used: $0.03) |

Command: `uv run python -m substantiate.evaluation.b0 --size 100 --seed 1`.
Per-question output: `data/runs/b0-dev.answers.jsonl` and `b0-dev.verdicts.jsonl`
(git-ignored). Summary: `data/runs/b0-dev.summary.json`. MLflow experiment `B0`.

## Results

| Measure | Value |
|---|---|
| Accuracy (judge "correct") | 0.12, 12 of 100 |
| 95% bootstrap interval | 0.06 to 0.19 |
| 95% Wilson interval (check) | 0.07 to 0.20 |
| Total cost | $0.0292 (about $0.0003 per question) |
| Tokens | 108,903 |
| Mean answer latency | 2.72 s per answer call (answer only, judge excluded) |
| Malformed replies after retry | 0 in the final run |

Models: 100 of 100 answers used `anthropic/claude-haiku-5-5`; 100 of 100 verdicts
used `openai/gpt-6-luna`. No fallback was used.

## Interpretation

A closed-book model has no access to the 2024 filings these questions are drawn
from, so a low score is the expected floor. 0.12 is the number RAG variants must
beat by a clear margin, and the interval is wide enough that differences of a few
points on 100 questions are not meaningful.

## Caveats

- One run, one seed, 100 of 1,854 questions. The interval reflects sampling error
  of the 100 questions only.
- Accuracy depends on the judge. The judge agrees with human labels 48 of 50 times
  on a different dataset, so judge error on ViDoRe answers is not measured.
- Latency covers the answer call only, for the one invocation that wrote these
  answers. It is not a whole-system latency.

## Run history (for transparency)

The first attempt failed on question 443. Its answer was cut at the 1024-token
output cap (`finish_reason=length`), so the JSON did not validate on three tries.
Nineteen answers had already been written with the old prompt, which set no
length limit. I changed the prompt to ask for a short English answer and raised
the B0 output cap to 2,048 tokens. I moved the old answers to
`data/runs/b0-dev.answers.old-prompt.jsonl` and re-ran all 100 questions with the
new prompt, so every graded answer uses one prompt. The 19 old answers were
recorded at $0.0059. Three failed attempts on question 443 and two diagnostic calls
were not written to the answer file, so their cost is not in this report.
