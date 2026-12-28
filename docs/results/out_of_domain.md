# Out-of-domain check: HotpotQA (step 268)

Status: **complete for HotpotQA. FEVEROUS not run** (reason below). Every number here is out-of-domain: general Wikipedia questions, not AI/ML.

Question of the step: does the evidence-first pipeline run end to end on text outside AI/ML, and how does it compare with closed-book B0 on the same questions?

## Setup

- **Dataset:** HotpotQA distractor, validation split, first 20 questions with resolvable gold facts (`hotpotqa_gold`, fixed order, reproducible). Labelled `out-of-domain` in the summary.
- **Knowledge base:** every context paragraph of the 20 questions, gold and distractor, one item per distinct paragraph: 199 sources. Each paragraph is a Wikipedia article, typed `WIKI_ARTICLE`, undated. Retrieval must find the gold paragraph among the distractors. This is easier than open-domain retrieval over all of Wikipedia.
- **Pipeline:** production graph, same settings as step 257 (BM25 k = 5, review off, contradiction node off, iteration limit 3, tier cheap for pipeline stages, strong for drafting). Freshness rule on, but it has no effect: the paragraphs are undated.
- **B0:** closed-book, one call per question, no retrieval.
- **Grading:** token F1 against the short gold answer (`token_f1`), with a bootstrap CI. No model judge. No status gold exists for HotpotQA, so status agreement is not measured.
- **Run:** `python -m substantiate.evaluation.evidence_first --dataset hotpotqa --cap-usd 0.30`. Output: `data/runs/evidence-first-hotpotqa/` (git-ignored).

## Pilot and full run

- Pilot: 2 questions, cap USD 0.02, spent USD 0.0032. Output folder was removed after reading; it is not a result.
- Full run: 20 questions, cap USD 0.30, spent **USD 0.0378** (evidence-first 0.0344, B0 0.0034). The cap was about 8 times the measured cost, so it was not the limit.
- The first full attempt was killed by an outer `timeout` at 19 of 20 evidence-first records. The run was resumed (`run_full` skips finished records). Final files: 20 unique records per variant, none empty, none with an error. The resumed invocation's counters in `summary.json` (`answered 1, skipped 19`) describe that invocation only. `evidence-first.summary.json` is computed over all 20 records.

## Results

| Measure | B0 (closed-book) | Evidence-first |
|---|---|---|
| Token F1, mean (95% CI) | 0.090 (0.062–0.122) | 0.034 (0.021–0.049) |
| Answer rate (non-empty answer) | 20/20 | 17/20 |
| Abstention (`No verified answer`) | not defined | 3/20 |
| Gold string in answer (crude check, see caveat) | 11/20 | 11/20 |
| Citation pass share | not defined (no citations) | 1.00 |
| Unsupported sentence rate | not defined | 0.00 |
| Mean cost per question (USD) | 0.00017 | 0.0017 |
| Mean latency (s) | 2.1 | 28.2 |

Abstentions: `5a8e3ea9` (Greenwich Village, New York City), `5abd9452` (YG Entertainment), `5ab3b0bf` (1999). On `5abd9452` B0 gives the correct answer and evidence-first abstains.

Answer-level observations from reading the 20 pairs (one reader, not validated):
- Every drafted answer opens with `Low confidence: the supporting sources are tertiary or unrated.` All 17 drafted answers carry this line.
- 15 of 17 drafted answers list `needs 2 independent sources, has 1`. All 17 list `evidence date unknown`. One paragraph per article gives one source per lineage, so the two-source rule cannot be met on this set.
- Yes/no questions: the drafted answer often names the entities and facts but does not say "yes" or "no" (e.g. `5a8b57f2`, gold `yes`). Token F1 and the gold-string check both miss this.

## Caveats

- **Token F1 penalises long answers.** Evidence-first writes claim sentences; gold answers are 1–5 words. F1 measures overlap, not correctness, so the low F1 mostly reflects answer length. Use it only as a weak signal.
- **Gold-string check is crude.** It is a normalised substring test, one grader, no second reader. It cannot tell a correct answer from a wrong one that repeats the gold string.
- **B0 has likely seen these facts.** Wikipedia is in pretraining data, and HotpotQA questions concern well-known articles. B0's score mostly reflects parametric memory, not a fair baseline for retrieval.
- **Citation metrics show grounding, not correctness.** The citation gate checks that each sentence cites a retrieved source. It does not check that the source answers the question.
- **Source tier drives the "Low confidence" line.** Wikipedia paragraphs are typed `WIKI_ARTICLE` and tiered tertiary. Tiers rank how reputable a source is and how clearly it states facts. Wikipedia is not required; it is a common, readable source. The tier is intended, so the banner is the rule working as designed on this set, not a defect.
- **Sample size.** 20 questions. The CIs above are the only uncertainty estimate; they overlap for the two variants.

## FEVEROUS: not run

- Adapter exists (`src/substantiate/evaluation/feverous.py`) and local data is present (`data/raw/feverous/default/validation`).
- Checked this step: the first three validation items have gold evidence with `text = None` (`7389`, `13969`). The text needs the Wikipedia dump, which is not in this copy. Without it, no gold evidence can be shown or compared, so FEVEROUS cannot be run honestly.
- Recorded as a limitation. It is not claimed as done.

## What this shows

- The core runs end to end on out-of-domain text: 20 of 20 questions processed, no crashes, no errors, citation gate passes on every drafted sentence.
- On these measures the pipeline does not beat closed-book B0. Token F1 is lower; the gold-string check ties at 11/20; B0 costs about 10× less and answers in about 1/13 the time.
- The "Low confidence" banner on every drafted answer is a source-typing effect, not evidence of a wrong answer.
- This is not a test of generalisation. It is one small, Wikipedia-only set, with a closed-book baseline that likely knows the answers.

## Decisions

1. Source tiers unchanged. `WIKI_ARTICLE` stays tertiary, as the tiering intends.
2. No answer-correctness judge and no yes/no-specific check added in this step. The judge (steps 83–84) was calibrated only on AI/ML labels, so its scores on these questions would be unvalidated. A yes/no check would be an ad hoc rule. Correctness for out-of-domain text needs its own labels, which is owner work and belongs with step 270.
3. FEVEROUS not run. Gold text needs the Wikipedia dump, which is not in this copy. Owner decision whether to download it.
