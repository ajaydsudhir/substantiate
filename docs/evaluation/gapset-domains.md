# Datasheet template: domain gap sets

Use this for each domain gap set (plan R9). Copy it to the set's folder, fill every field, and delete the notes in italics. A field left empty is a gap, not a default.

## Identity

- Set name:
- Version and date:
- Domain (one of `sources/descriptor.py` `Domain`):
- Items: (target 10; state the real count)
- Item file:
- Snapshot manifest:

## Purpose and intended use

What the set tests, and what it does not test.
*Example wording: tests whether the system gives the right answer status on claims in this domain when public benchmarks do not.*

## Collection and source selection

- Topics and how each was chosen:
- Sources, by type and by licence:
- Sources refused and why (robots.txt, terms, paywall):
- Each source fetched and snapshotted before drafting. Snapshot kind (abstract, landing page, full text) and its limit:

## Labels

- `answer_status` values used, each with its definition.
- Lineage rule: how independent sources are counted.
- `required_independent_sources` per item, and who set it.

## Quote rule

Every gold quote must occur in the snapshot of its source after whitespace normalisation. The validator `check_domain_set` in `evaluation/gapset.py` enforces this and reports missing domains, unknown statuses, missing evidence and too few lineages.

## Annotation procedure

1. Model drafts items from snapshots. Model and cost:
2. Validator run: `check_domain_set` problems resolved (record the count):
3. Owner reviews each item against its snapshot and records a verdict per quote:
4. Second person checks at least 10 items. Name or role of the second person:
5. Overrides, and the reason for each:

## Agreement

State the agreement measured between the owner and the second person on `answer_status` and on quotes. If no second pass was done, say so: the agreement is not measured.

## Temporal limits

The `answer_date` of the set, and the latest source date. Questions about "current" facts are answered as of that date only.

## Known weaknesses and exclusions

- Coverage gaps by domain:
- Items dropped and why:
- Anything the set cannot test:

## Licence and terms

Licence of the items and of the sources they quote. Sources whose terms forbid the use are excluded.
