# Split storage into persistent and session schemas, de-duplicate by content hash and lineage key

## Context and Problem Statement

The system keeps two kinds of data with different lifetimes. Sources, extracted evidence and vectors are a knowledge base that grows across investigations. Investigations, claims, relationships and trace events belong to one user session and must be deletable without touching the knowledge base. Passages recur: mirrors, copies and repeated fetches produce the same text many times, and the same work appears under several identifiers. This decision covers the database layout, the de-duplication keys and the migration tooling. It does not cover retrieval scoring (ADR 0005) or the PDF parser (ADR 0006).

## Considered Options

Layout:

* One Postgres database with two schemas: `persistent` and `session`
* One schema with a `session_id` column on every table, purged by delete
* Separate databases for the knowledge base and the sessions

Evidence de-duplication:

* Unique on `content_hash`, across all sources
* Unique on `(source_id, content_hash)`, per source

Source de-duplication:

* Unique on the raw `origin` string
* Unique on `lineage_key`, the normalised identifier of the work

## Decision Outcome

Chosen options: two schemas in one database, evidence unique on `content_hash`, and sources unique on `lineage_key`.

Layout: the `persistent` schema holds `sources`, `evidence` and `evidence_occurrences` (where each evidence row was found), including the pgvector column and the full-text index. The `session` schema holds `sessions`, `investigations`, `claims`, `evidence_relationships` and `trace_events`. Purging a session deletes its investigations, and the foreign keys with `ON DELETE CASCADE` remove the rest. Nothing in `persistent` is deleted by a purge. One database keeps the vector and session rows in one transaction and needs one connection string.

Evidence: a passage with the same normalised text has the same `content_hash`, so a repeated passage is stored once and the first copy is returned. The hash is SHA-256 of the text with runs of whitespace collapsed. Two different sources can therefore share one evidence row. This is intended: the evidence is the passage, and its source is the first place it was found.

Sources: the first version was unique on the raw `origin` string. That was wrong. `10.1000/abc` and `https://doi.org/10.1000/ABC` name one work but are different strings, so the same paper was stored twice. The constraint moved to `lineage_key`, computed by `substantiate.domain.independence.lineage_key`. The migration was still unmerged when this changed, so it was edited in place rather than followed by a second migration.

Migrations use Alembic. The initial revision was generated from the models and reviewed by hand. A test compares the migrated database with the models and fails on any difference.

Keyword search is not in the database. The retrieval decision (ADR 0005) keeps BM25 in the application process, so the `ix_evidence_content_fts` index is a plain Postgres full-text index. It is kept because the plan lists it, and it is the fallback path if in-app BM25 stops scaling. It is not used by the BM25 path.

### Consequences

* Good, because a session purge cannot delete knowledge-base rows. A test checks this.
* Good, because repeated passages and repeated works are stored once, which reduces embedding and storage cost.
* Good, because the migration is reproducible from the models, and drift fails a test.
* Bad, because the evidence hash treats two different sources' identical text as one row, so a per-source citation count needs a join through the relationships table, not a column on evidence.
* Bad, because one database means a session purge and a knowledge-base write share a server and its backups. A separate database would isolate them, at the cost of a second connection string and no cross-schema foreign keys.
* Bad, because the lineage key is only as good as its normalisation rules. A preprint and its journal version count once only when an alias is recorded. Nothing infers the alias.

### Drop conditions

* Move the knowledge base to its own database if the session purge and the knowledge-base writes need separate backups or access rights.
* Add `(source_id, content_hash)` uniqueness if per-source evidence counts become a headline metric and the shared-row design makes them wrong.
* Remove the full-text index if no path uses it after the phase 6 retrieval work.
