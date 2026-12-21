# Retrieval results (phase 6)

Method: retrieval only. No LLM answer was generated, so no answer-level B1/B2 metric exists yet. Answer-level measurement is deferred to phase 8. Runs use `python -m substantiate.evaluation.retrieval_bench`; raw JSON is in `data/runs/retrieval-<stem>.json` (git-ignored). Metric is nDCG@10 unless noted. Intervals are 95% bootstrap CIs over queries (`evaluation/bootstrap.py`). Paired differences use the same queries for both variants.

Variants:
- **B1**: dense only (Qwen3-Embedding-0.6B, cosine over pgvector).
- **B2 full**: keyword (bm25s) + dense, reciprocal rank fusion (k=60), reranker (BAAI/bge-reranker-v2-m3) over the top 30 fused candidates.
- **B2 without X**: B2 with one component switched off. "Without fusion" interleaves the two first-stage lists by rank instead of fusing them. "Without reranker" uses the fused order.

## 1. ViDoRe V3 finance_en (page level, 100 dev queries, seed 1)

Knowledge base: 41,529 rows, all ingested documents (ViDoRe finance, ViDoRe cs, UniDoc finance). The pool is larger than the finance corpus alone, so scores are harder than a finance-only run would be. Gold pages: 469 of 469 found in the knowledge base.

| Variant | nDCG@10 (95% CI) | Recall@10 | MRR |
|---|---|---|---|
| B1 dense only | 0.3799 (0.3228 to 0.4379) | 0.4294 | 0.5268 |
| keyword only | 0.1050 (0.0709 to 0.1444) | 0.1365 | 0.1543 |
| **B2 full** | **0.4303 (0.3746 to 0.4862)** | 0.4481 | 0.6365 |
| B2 without keyword | 0.4285 (0.3719 to 0.4894) | 0.4307 | 0.6237 |
| B2 without dense | 0.2078 (0.1545 to 0.2677) | 0.2130 | 0.3248 |
| B2 without fusion | 0.4299 (0.3741 to 0.4859) | 0.4481 | 0.6365 |
| B2 without reranker | 0.3257 (0.2728 to 0.3810) | 0.3802 | 0.4899 |

Paired differences (B2 full minus variant, nDCG@10):

| Comparison | Difference (95% CI) |
|---|---|
| vs B1 dense only | +0.0504 (+0.0073 to +0.0934) |
| vs without reranker | +0.1046 (+0.0514 to +0.1577) |
| vs without fusion | +0.0005 (+0.0000 to +0.0013) |
| vs without keyword | +0.0018 (-0.0294 to +0.0339) |
| vs without dense | +0.2226 (+0.1641 to +0.2803) |

## 2. BEIR SciFact (100 test queries, all 5,183 documents)

| Variant | nDCG@10 (95% CI) | Recall@10 | MRR |
|---|---|---|---|
| B1 dense only | 0.7176 (0.6398 to 0.7899) | 0.8267 | 0.6898 |
| keyword only | 0.7311 (0.6620 to 0.7953) | 0.8478 | 0.7014 |
| **B2 full** | **0.7853 (0.7156 to 0.8492)** | 0.8777 | 0.7612 |
| B2 without keyword | 0.7699 (0.6982 to 0.8367) | 0.8530 | 0.7506 |
| B2 without dense | 0.7930 (0.7235 to 0.8557) | 0.8777 | 0.7695 |
| B2 without fusion | 0.7852 (0.7153 to 0.8491) | 0.8777 | 0.7612 |
| B2 without reranker | 0.7733 (0.7034 to 0.8368) | 0.8722 | 0.7465 |

Paired differences (B2 full minus variant, nDCG@10):

| Comparison | Difference (95% CI) |
|---|---|
| vs B1 dense only | +0.0677 (+0.0162 to +0.1291) |
| vs without reranker | +0.0120 (-0.0231 to +0.0500) |
| vs without fusion | +0.0001 (+0.0000 to +0.0003) |
| vs without keyword | +0.0154 (-0.0137 to +0.0508) |
| vs without dense | -0.0077 (-0.0235 to +0.0062) |

Cross-check: the earlier spike runs (exploration before the package was built) gave B1 0.7165 (Qwen3), keyword 0.7311 (bm25s, exact match), and keyword + reranker 0.7930 (exact match). The retrieval package reproduces them.

## 3. BEIR SCIDOCS (100 queries, gold + 5,000 seeded distractors, seed 0)

| Variant | nDCG@10 (95% CI) | Recall@10 | MRR |
|---|---|---|---|
| **B1 dense only** | **0.3658 (0.3156 to 0.4182)** | 0.3685 | 0.5733 |
| keyword only | 0.2669 (0.2174 to 0.3171) | 0.2725 | 0.4265 |
| B2 full | 0.2911 (0.2461 to 0.3372) | 0.2990 | 0.4788 |
| B2 without keyword | 0.3045 (0.2593 to 0.3499) | 0.3210 | 0.4865 |
| B2 without dense | 0.2829 (0.2376 to 0.3301) | 0.2870 | 0.4691 |
| B2 without fusion | 0.2909 (0.2450 to 0.3377) | 0.3010 | 0.4754 |
| B2 without reranker | 0.3333 (0.2815 to 0.3852) | 0.3300 | 0.5328 |

Paired differences (B2 full minus variant, nDCG@10):

| Comparison | Difference (95% CI) |
|---|---|
| vs B1 dense only | -0.0748 (-0.1039 to -0.0473) |
| vs without reranker | -0.0422 (-0.0697 to -0.0168) |
| vs without fusion | +0.0002 (-0.0036 to +0.0042) |
| vs without keyword | -0.0134 (-0.0221 to -0.0047) |
| vs without dense | +0.0081 (-0.0033 to +0.0202) |

SCIDOCS is a negative result for this stack: B2 is worse than dense alone, and the reranker lowers quality. The distractors are random, so this is not a test of hard negatives.

## Findings

1. **Dense beats keyword on ViDoRe and SCIDOCS.** On SciFact keyword is slightly ahead of dense (0.7311 vs 0.7176, CI overlaps heavily).
2. **Hybrid helps on ViDoRe and SciFact.** B2 full vs B1 is +0.050 (ViDoRe) and +0.068 (SciFact). On SCIDOCS, B2 full is below B1 (-0.075).
3. **Reciprocal rank fusion adds nothing measurable once the reranker runs.** Differences vs no fusion are +0.0005, +0.0001, +0.0002, all with CIs that touch 0. Fusion is kept because it is the cheap first stage that feeds the reranker. Its value is not shown by these runs.
4. **Reranker threshold (ADR 0005).** The drop rule is: drop the reranker if its gain over the hybrid first stage is below 0.02 nDCG@10.
   - ViDoRe: +0.105 (CI +0.051 to +0.158). Above threshold.
   - SciFact: +0.012 (CI -0.023 to +0.050). Below threshold. CI includes 0.
   - SCIDOCS: -0.042 (CI -0.070 to -0.017). Below threshold; the reranker hurts.
   - The rule fires on two of three sets. The plan requires B2 to include the reranker, so B2 keeps it. The ADR decision is open (see below).
5. **Keyword adds little on ViDoRe and SciFact, and hurts on SCIDOCS.** Full minus without-keyword: ViDoRe +0.002 and SciFact +0.015 (both CIs include 0). SCIDOCS -0.013 (CI excludes 0): removing keyword improves SCIDOCS.
6. **Latency.** The reranker scored 1,200 pairs across the three runs: median 12.5 ms per pair, p90 52 ms (fp16 on RTX 4050, batch 32, max length 512). Logged as `rerank_done` in the run logs.

## Limitations

- 100 queries per set. Intervals are wide (about ±0.05 to ±0.07 on absolute nDCG@10). A paired CI that includes 0 is not evidence of a gain.
- ViDoRe pool includes other corpora. Page-level gold means a near-duplicate page in another document counts as a miss.
- SciFact has 300 test queries in full; this run uses 100. The ADR 0005 embedder rule asks for the full split. The embedder decision is not re-tested here.
- SCIDOCS uses random distractors, not hard negatives. The reranker's negative result may be specific to this distractor set.
- No answer-level evaluation (B1/B2 answer correctness or citation accuracy). Deferred to phase 8.
- The benchmark uses no paid LLM calls and no paid search providers.

## Open decision

ADR 0005's reranker drop rule fires on SciFact and SCIDOCS. Options:
1. Keep the reranker and scope ADR 0005 to document retrieval (ViDoRe gain is large).
2. Drop the reranker for general-purpose retrieval and keep it only for the document pool.

This document does not change ADR 0005. The decision belongs to the project owner.
