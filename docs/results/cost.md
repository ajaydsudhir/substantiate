# Measured cost per investigation

All figures come from the recorded dev runs in `data/runs` (git-ignored). Nothing
here is an estimate. Each row names the file the number was summed from.

Costs are in USD as the runner recorded them. Answer cost is the variant's own
budget delta per question. Judge cost is the grading call per question.

## Per question, ViDoRe V3 finance dev

| Variant | Questions | Answer cost | Judge cost | Latency (mean) | Source |
|---|---|---|---|---|---|
| B0 closed-book | 100 | $0.00021 | $0.00009 | 2.7 s | `b0-dev.answers.jsonl`, `b0-dev.verdicts.jsonl` |
| B2 hybrid RAG | 100 | $0.00046 | $0.00010 | not recorded | `final-tier/verified-rag-dev.b2.answers.jsonl`, `...b2.verdicts.jsonl` |
| B3 hybrid plus verification | 100 | $0.00096 | $0.00010 | about 10 s (agents.md, first run) | `final-tier/verified-rag-dev.b3.answers.jsonl`, `...b3.verdicts.jsonl` |
| B4 single agent | 10 | $0.0160 | $0.00015 | 133 s | `agents-dev/agents-dev.summary.json` |
| B5 orchestrator | 10 | $0.0177 | $0.00016 | 144 s | same |
| B6 with contradiction node | 10 | $0.0167 | $0.00014 | 137 s | same |

The B3 answer cost includes its passage verdicts. The entailment checks used for
the citation measures have no cost field per item, so they are missing from the
per-item sums. The primary run's total spend was $0.22, recorded in
`final-tier/verified-rag-dev.json`. The per-item sums for that run add up to about
$0.16, and the difference is those checks.

## Cost per correct answer

Total cost over the questions, divided by the number of correct labels. Small
counts make these figures unstable. Read them as orders of magnitude.

| Variant | Correct | Total cost | Cost per correct answer |
|---|---|---|---|
| B0 (100 questions) | 12 | $0.029 | $0.0024 |
| B2 (100 questions) | 31 | $0.056 | $0.0018 |
| B3 primary (100 questions) | 30 | $0.105 | $0.0035 |
| B4 (10 questions) | 1 | $0.161 | $0.161 |
| B5 (10 questions) | 1 | $0.178 | $0.178 |
| B6 (10 questions) | 1 | $0.168 | $0.168 |

B0, B2 and B3 are within a factor of two of each other per correct answer. The
agent variants cost about 17 to 18 times more per question than B3 (primary run)
and produced one correct answer in ten. Their accuracy is too small to rank the
agents, but their cost is measured, and it is high.

## Against the estimate

The architecture estimated about $0.02 for one investigation of 150k input and 20k
output tokens (`docs/architecture.md`, section 7). The measured agent cost per
question, $0.016 to $0.018, is close to that. B3 costs far less because it runs one
retrieval, one verdict per passage and one answer call, with no planning loop.

## Limits of these numbers

- Dev subsets only: 100 questions for B0 to B3, 10 for the agents. The final
  full-run cost is not in this file (plan commit 207).
- Spend is recorded when a call returns. A failed worker's paid call that
  returns no reply is not added to the run budget. The agents report says so, and
  the cost can be low by one call per failure.
- Entailment checks have no per-item cost (see above).
- Latency for B2 was not recorded. B3's latency comes from the first agents run
  noted in `docs/results/agents.md`, not from the primary run.
