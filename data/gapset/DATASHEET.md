# Datasheet: gap set (step 256)

Review date: 2026-12-28. Status: reviewed, pending owner approval. Path chosen by the model; the owner may move it.

## Purpose and intended use

The gap set is a small benchmark of 30 AI/ML research questions. It tests whether an evidence-first RAG system (ADR 0017) gives the right answer status when public benchmarks do not: whether evidence is sufficient, primary, current, and whether sources conflict. It is used in step 257 (evidence-first pipeline against closed-book baseline B0), step 258 (calibration of the answer-confidence rule), and step 270 (full results). It is not a training set and not a general benchmark of factuality.

## Collection and source selection

- 15 topics, 2 items per topic. Topics are claims disputed, outdated, overstated or reported in the literature (`data/gapset/topics.json`).
- Sources: arXiv records and one Nature DOI named in `data/gapset/README.md`. Each source was fetched and snapshotted before drafting (`data/raw/gapset/snapshots/`, git-ignored). The manifest is `data/gapset/snapshots.manifest.json`.
- One source (Nature DOI, `model-collapse`) was refused by robots.txt and is cited by no item.
- Drafts (a working file, not published) were written by a model (`anthropic/claude-haiku-5-5`) from the snapshots. Each draft quote had to occur verbatim in its snapshot. Spend: 0.0145 USD.

## Snapshot limitation (important)

Every snapshot is the landing page or abstract of the paper (about 4 KB each), not the full text. All evidence and gold answers are therefore abstract-level. Where a full paper may state more (for example the Chinchilla tokens-per-parameter ratio in `compute-optimal-tokens-01`), the gold answer says the limit is the abstract. Results on this set measure the system on abstracts.

## Labels

- `answer_status` (gold): `strong`, `limited`, `contradictory`, `outdated`, `unreliable`, `insufficient`, `none`, as defined in `domain/answer_status.py`. Final values are in `data/gapset/review.md`. Counts in `items.jsonl`: limited 18, insufficient 10, outdated 2.
- `contradictory`: two independent lineages conflict (README rule 6). Not used in the final set.
- `outdated`: a later primary source replaces the claim.
- `insufficient`: the quoted sources do not answer the question. The quote shows the gap.
- `limited`: one lineage supports the answer, or the abstract supports it only partly.
- `verified` in `items.jsonl` means the owner checked the item against the snapshot. It does not mean the scientific claim is settled.

## Evidence-verdict definitions

Per quote, the owner records `supported`, `partly`, `not supported` or `unclear`. The owner's verdicts are in `review.md`. Four replacement quotes (`dense-vs-bm25-zero-shot-02`, `model-collapse-02`, `self-rag-factuality-02`, `rag-improves-factuality-02`) replaced publication-date lines, which show no content. All four are verbatim in their snapshot and were recorded as `supported` by the owner.

## Annotation procedure

1. The model drafted items from snapshots (above).
2. The model proposed status and gold corrections from the abstracts (a working file, not published).
3. The owner reviewed each item, accepted or edited the proposal, and recorded verdicts in `review.md`.
4. Overrides applied: `emergent-abilities-01`, `chain-of-thought-reasoning-01` set to `limited`; `sufficient-context-02` set to `insufficient` with abstract-only gold.
5. `items.jsonl` was generated from `review.md`, with the working drafts for the question and metadata, and checked by the loader (`GapSetAdapter`, 30 items, all quotes verbatim).

## Agreement and second annotator

**No second annotator pass was performed.** The second-pass list (10 items, `review.md`) was not checked by a second person. Agreement on `answer_status` and on evidence quotes is therefore **not measured**. No kappa or other agreement statistic is reported. A second pass by an independent person is required before agreement can be stated.

## Source lineage and independence

- `lineage` is `lineage_key(source_id)`: for arXiv records, `arxiv:<id>`. Two quotes from the same paper count as one lineage.
- `required_independent_sources` is 2 for every item (proposed; owner to confirm). Items with one lineage have `sufficient: false` in the loader, which matches their `limited` status.
- Two items have two lineages but status `limited` (`emergent-abilities-01` and `chain-of-thought-reasoning-01`, after the owner's edits). The loader labels them `sufficient: true`. Read the status and the label together.
- A paper that cites another does not count as independent replication.

## Temporal limitations

Each item is answered as of 2026-12-26 (`answer_date`). The sources are dated 2001 to 2024. No item checks later literature, so status for "current" questions is `insufficient` by design.

## Tier

Every evidence entry is `primary`: all sources are arXiv preprints or peer-reviewed papers (`domain/tiering.py`, types `preprint` and `peer_reviewed_paper`). The owner's proposed tier `core` is not in the repository's tier vocabulary (`primary`, `secondary`, `tertiary`, `unrated`) and was not used.

## Known weaknesses and exclusions

- Abstract-only evidence (above).
- Single annotator; agreement not measured.
- 30 items: confidence intervals will be wide.
- `kaplan-scaling-01` and `kaplan-scaling-02` test the same pair of papers.
- `vit-data-needs-02` asks about compute, not data. Its topic is data needs.
- `qlora-4bit-loss-02` relies on the authors' own assessment of benchmarks. Weak item.
- `chain-of-thought-reasoning-01` and `emergent-abilities-01` are interpretation disputes, not factual contradictions. Their status is `limited`.
- A figure from a full paper (93% autorater accuracy, `sufficient-context`) appeared in an earlier review note. It is not part of this dataset's evidence and must not be used for scoring.
- Excluded: the Nature DOI item (robots.txt refusal).

## Human approval

- Owner verdicts and status decisions: recorded in `review.md`.
- Datasheet, tier convention and `required_independent_sources`: **pending owner approval**.
- Second-annotator pass: **not performed**.
