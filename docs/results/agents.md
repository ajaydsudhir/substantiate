# Agent results: B3 to B6 on a dev subset (phase 8)

Method: ViDoRe V3 finance_en, 10 questions, seed 1, k = 5. Runs use `python -m substantiate.evaluation.agent_bench --cap-usd 2.00`, which runs B3 (the verified RAG variant), B4 (single agent), B5 (orchestrator with workers), and B6 (orchestrator with contradiction investigation) on the same questions.

- **Retrieval**: the B2 full hybrid retriever (keyword and dense, reranked) over the local ViDoRe index. Every worker searches this same index. There is no live web or scholarly search, so the workers do not add independent sources.
- **Verifier**: `anthropic/claude-haiku-5-5` for passage verdicts, as set for this run. The shipped cheap tier is `openai/gpt-6-luna` (`src/substantiate/llm/tiers.yaml`).
- **Judge**: `openai/gpt-6-luna`, pinned, compares each answer with the gold answer.
- **Iteration limit**: 3 rounds for B4 to B6.
- **Cap**: $2.00 for the whole run, split 70% for answers and 30% for grading, so each variant had $0.35 for answering and $0.15 for grading. No variant reached its cap (`stopped` is empty for all four).
- **Spend**: the first run (all four variants, code before the review fixes) cost about $0.50. The second run regenerated B4 to B6 from the final code and reused B3's answers, because B3's code did not change. It cost about $0.51. Total: about $1.01, within the approved $1 to $3.
- **Data**: `data/runs/agents-dev/` (git-ignored). Summary: `agents-dev.summary.json`. The first run's files are in `superseded-prefix-fix/`.
- **Intervals**: 95% bootstrap over questions (`evaluation/bootstrap.py`).

## Results

Accuracy is the judge's `correct` fraction. An abstention is incorrect.

| Variant | Accuracy (95% CI) | Answer statuses | Answer cost | Mean seconds per question |
|---|---|---|---|---|
| B3 | 0.20 (0.00 to 0.50) | strong 2, limited 3, none 5 | $0.013 | 9.8 (first run) |
| B4 | 0.10 (0.00 to 0.30) | contradictory 5, insufficient 4, limited 1 | $0.160 | 133 |
| B5 | 0.10 (0.00 to 0.30) | contradictory 3, insufficient 4, limited 2, unreliable 1 | $0.177 | 144 |
| B6 | 0.10 (0.00 to 0.30) | contradictory 2, insufficient 6, limited 2 | $0.167 | 137 |

Grading cost was $0.0007 to $0.0016 per variant.

## What the numbers say

1. **No measurable accuracy difference.** B3 scored 2 of 10 and each agent variant scored 1 of 10. The intervals overlap almost completely, so this subset cannot rank the variants. A difference of one question is not evidence.
2. **No agent variant reached STRONG.** The corpus has no publication dates, so every claim's evidence is "date unknown". The sufficiency rule treats undated evidence as a gap, so the agent variants cannot get a STRONG status here. This is a design outcome of the rule on this corpus, not a finding about the agents' answers. B3 is not subject to that rule, which is why its status counts differ.
3. **CONTRADICTORY is the most common status for B4 to B6** (10 of 30 variant-questions). The contradiction verdicts come from the Haiku verifier on single passages and were not audited by hand. Their precision is unknown, so these counts should not be read as evidence that the sources disagree.
4. **The answers are not comparable in style.** Agent answers are claim sentences, each citing its supporting evidence, built without an LLM writing the body. B3's answers are LLM-written prose. The judge compares both with the gold answer, but a claim list may score differently from a prose answer for reasons unrelated to correctness.
5. **Agents are about 14 times slower and about 13 times dearer per question.** Each question takes 130 to 145 seconds for B4 to B6, against about 10 seconds for B3. Answer cost is $0.016 to $0.018 per question, against $0.001 for B3. The cause is the loop of rounds and verification calls.
6. **B6's contradiction investigation did not change accuracy on this subset.** B6 and B5 both scored 1 of 10. The status mixes differ only slightly (B6: contradictory 2, insufficient 6; B5: contradictory 3, insufficient 4). This run does not show whether the investigation step helps.

## Limitations

- **Ten questions.** The intervals are very wide, and a rank order cannot be drawn from them. The 100-question B3 run is in `docs/results/verification.md`.
- **One index, no independence.** Every worker reads the same local index, so the "independent sources" rule is not exercised. Lineage checks were tested on the unit level only.
- **Undated corpus.** See result 2. Date-dependent behaviour (the staleness check and the refresh node) is not tested on this data.
- **Unaudited verdicts.** The verifier's passage verdicts and contradiction calls were not checked by hand.
- **Spend recorded late for a failed worker.** If a worker fails in the middle of a paid call, the spend of that call is not added to the run budget. The worker returns only a gap. The cost can be undercounted by one call per failure.
- **Ingest errors outside the handled set escape the worker.** `search_ingest` catches fetch and parse errors. Any other exception ends the worker node, and the evidence it already stored is lost for that round.
- **Paid overshoot.** The PaperQA adapter charges after the paid call, so a call that crosses the limit is counted only after it has been paid for.
- **The answer body is not LLM-drafted.** `verification.answer.draft_body` returns free text with no citations, so the citation check cannot verify it. It is unused in the product path.

## Reproduce

```
uv run --group ml python -m substantiate.evaluation.agent_bench --cap-usd 2.00
```

Outputs are resumed from disk per variant. Delete `data/runs/agents-dev/b4.*` (and `b5.*`, `b6.*`) to regenerate them. This spends money.
