# Gap set: topics, item format and annotation guide

The gap set tests what public benchmarks do not: source credibility, sufficiency,
corroboration and temporal relevance. Public sets (QASPER, SciFact, ViDoRe and
the others) mostly ask whether a passage supports an answer. The gap set asks
whether the evidence available is enough to answer, whether it is primary, and
whether it is still current.

This directory holds the plan, the guide and the source list. Items, snapshots
and the datasheet are added by commits 200 to 202.

## Scope

- Domain: AI and machine learning research claims.
- Size: 15 topics, 30 verified items, and a second pass on 10 of them.
- Every item rests on primary sources (papers, the authors' own releases,
  official documentation) that were fetched and snapshotted before drafting.
- Items are written in English. Each names the date the answer was true.

## Topics

Each topic is a claim in the literature that is disputed, outdated or overstated.
The arXiv records below were checked by title on the day this file was written.
The Nature DOI was checked for a live record only, not by title. The content of
each source is checked by hand in commit 201.

| # | Topic id | Status of the claim | Primary sources |
|---|---|---|---|
| 1 | `emergent-abilities` | disputed | arXiv 2206.07682 (Wei et al., 2022); arXiv 2304.15004 (Schaeffer et al., 2023) |
| 2 | `compute-optimal-tokens` | disputed | arXiv 2203.15556 (Hoffmann et al., 2022); arXiv 2404.10102 (Besiroglu et al., 2024) |
| 3 | `kaplan-scaling` | outdated | arXiv 2001.08361 (Kaplan et al., 2020), superseded by 2203.15556 |
| 4 | `dense-vs-bm25-zero-shot` | overstated | arXiv 2104.08663 (Thakur et al., 2021, BEIR) |
| 5 | `long-context-position` | overstated | arXiv 2307.03172 (Liu et al., 2023) |
| 6 | `model-collapse` | disputed | DOI 10.1038/s41586-024-07566-y (Shumailov et al., 2024); arXiv 2404.01413 (Gerstgrasser et al., 2024) |
| 7 | `llm-judge-agreement` | overstated | arXiv 2306.05685 (Zheng et al., 2023) |
| 8 | `sycophancy` | reported | arXiv 2310.13548 (Sharma et al., 2023) |
| 9 | `vit-data-needs` | outdated | arXiv 2010.11929 (Dosovitskiy et al., 2020) |
| 10 | `self-rag-factuality` | overstated | arXiv 2310.11511 (Asai et al., 2023) |
| 11 | `qlora-4bit-loss` | overstated | arXiv 2305.14314 (Dettmers et al., 2023) |
| 12 | `chain-of-thought-reasoning` | disputed | arXiv 2201.11903 (Wei et al., 2022); arXiv 2402.01817 (Kambhampati et al., 2024) |
| 13 | `sufficient-context` | reported | arXiv 2411.06037 (Joren et al., 2025, ICLR) |
| 14 | `benchmark-contamination` | disputed | arXiv 2311.09783 (Deng et al., 2023) |
| 15 | `rag-improves-factuality` | overstated | arXiv 2005.11401 (Lewis et al., 2020) |

Status meanings:

- **disputed**: two or more primary sources reach conflicting conclusions.
- **outdated**: a later primary source replaces the claim, so the answer depends on the date.
- **overstated**: the source's claim is wider than its own evidence supports.
- **reported**: a single primary source, used to test credibility and sufficiency
  without a conflict.

Topic 13 is a design input as well: the advisory sufficiency check in the
orchestrator follows the sufficient-context idea (commit 159, `orchestration.assess`).

## Item format

One JSON object per line in `items.jsonl`. Fields:

```json
{
  "id": "gap-001",
  "topic": "emergent-abilities",
  "question": "Do emergent abilities of large language models appear sharply at a threshold scale?",
  "answer_date": "2026-12-01",
  "gold_answer": "...",
  "answer_status": "contradictory",
  "gold_evidence": [
    {
      "source_id": "https://arxiv.org/abs/2206.07682",
      "text": "exact quote from the snapshot",
      "tier": "primary",
      "lineage": "https://arxiv.org/abs/2206.07682"
    }
  ],
  "required_independent_sources": 2,
  "status": "draft"
}
```

Field rules:

- `question`: one question a reader would ask. It must be answerable from the gold
  evidence, or the item must say that the evidence is insufficient.
- `answer_date`: the date the answer is true as of. Sources are read as of that date.
- `answer_status`: one of the answer-status values used by the domain
  (`strong`, `limited`, `contradictory`, `outdated`, `unreliable`, `insufficient`,
  `none`). The gold label is decided by the annotator, not copied from the draft.
- `gold_evidence[].text`: an exact quote. The quote must occur in the snapshot
  of that source (see the checks below).
- `tier`: `primary`, `secondary`, `tertiary` or `unrated`, per the tiering rule
  (domain.tiering).
- `lineage`: the origin key used by the independence rule. Two entries with the
  same lineage (a preprint and its journal version, a mirror, a copy) count as one
  source.
- `required_independent_sources`: how many lineages the answer needs.
- `status`: `draft` after the drafting script, `verified` only after a person
  has checked it against the snapshot (commit 201).

## Annotation guide

1. Open the snapshot of the source, not the live page. The snapshot file name
   and hash go in the item's source list.
2. Find the sentence that answers the question. Copy it exactly into `text`.
   If no sentence answers it, set `answer_status` to `insufficient` and still quote
   the passage that shows the gap. An item without any quote is dropped.
3. Check the date. A source published after `answer_date` cannot support the
   answer as of that date. A source that was later replaced is `outdated`.
4. Assign `tier` from the source type, not from how much you agree with it.
5. Group entries by lineage. A preprint and its paper count as one lineage. An
   answer that rests on one lineage is `limited`, even if it cites many links.
6. Record a disagreement when two independent primary sources conflict. Do not
   pick a winner silently: use `contradictory` and name both sources in the notes.
7. A draft that fails a check below is fixed or dropped. It is never edited to
   fit the evidence.

## Checks before an item is verified

- Every `text` appears in the snapshot after whitespace normalisation.
- Every `lineage` matches the source record.
- The `answer_date` is written and every source is dated on or before it, or is
  marked as later.
- A second annotator checks 10 items. Agreement on `answer_status` and on the
  evidence quote is reported in the datasheet (commit 201).

## Drafting

The drafting script (`substantiate.evaluation.gapset`, commit 200) asks a strong
model to write questions and gold evidence from the fetched snapshots. It keeps
a draft only when every quote occurs in its source's snapshot. Drafts are
marked `draft`. The loader (`substantiate.evaluation.gapset_adapter`, commit 202)
refuses any row that is not `verified`. The model is not
the judge of its own drafts: every item still goes through the checks above
before it is marked `verified`.

## Licences and redistribution

Papers are cited, not redistributed. Snapshots are kept under `data/raw/`
(git-ignored) and are not committed. The repository commits the item file, the
source list and the datasheet, which contain quotes of at most one sentence per
item. Check each source's licence before quoting it, and record the licence in
the datasheet.

## Draft run (step 243)

- File: working drafts (not published), 30 draft items for 15 topics, 2 per topic. Status `draft` on every item: no item is verified yet (step 252).
- Command: `uv run python -m substantiate.evaluation.gapset --cap-usd 1.00`. Owner-approved cap: 1.00 USD.
- Spend: 0.0145 USD over 15 model calls, model `anthropic/claude-haiku-5-5` (strong tier). Run date 2026-12-26.
- One source, the Nature DOI for `model-collapse`, was refused by its robots.txt. No draft cites it; the two items use arXiv 2404.01413.
- The script accepts a draft only if every evidence quote occurs verbatim in the fetched snapshot. Gold answers and answer statuses are model drafts and are not yet checked by hand.
