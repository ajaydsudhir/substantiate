# Read-only replay of recorded investigations through the API routes

## Context and Problem Statement

The chat frontend needs a public, free demo that shows answers, evidence, trace and cost without keys, a database or a model call. The hosting decision (ADR 0015, superseded by 0016) puts that demo on a free static host. The demo must show real pipeline output, and must not be able to spend money or change data. Step 266 is this decision. Step 267 records the sample investigations it serves.

## Considered Options

* Replace the database with an in-memory SQL database for replay. The schema uses JSONB and pgvector, which SQLite does not provide, so this fails.
* A separate replay router with its own copies of the read routes. The frontend and the tests would then exercise two code paths, and the two would drift apart.
* Read-port replay: the read routes take a store from the application state. The SQL store is the default. The replay store serves recorded investigations from JSON files, and the same routes and frontend run unchanged.

## Decision Outcome

Chosen option: "Read-port replay", because the routes and the frontend are the code that the demo shows, and the replay store only has to answer the same reads from files.

* `api/read_port.py`: the routes read through a `ReadPort` (record, claims, trace, evidence, pending state). `SqlReadStore` is the default and keeps the old behaviour: one database session per request.
* `api/recording.py`: a recording is one finished investigation in one JSON file (format version 1): its record, claims with verdicts, trace and cited evidence with sources. `write_recording` takes the snapshot through the same read port, so a recording holds what the API returns.
* `api/replay.py`: `ReplayStore` loads every recording at start. A question matches a recorded question after case, spacing and final punctuation are ignored. Every recording belongs to one fixed replay session, so the routes' session check works unchanged. Asking returns the recorded investigation id, and nothing runs.
* Replay refuses decisions (409) and reports no pending review. A recording is a finished run.
* `replay_app()` builds no database engine, no model client and no search provider. It has no API key, so it is public and spends nothing. Its settings are separate (`REPLAY_DIR`), so it does not need `DATABASE_URL`.

### Consequences

* Good, because the demo runs the same routes, evidence viewer, trace and export as the local app, so what the demo shows is the real code path.
* Good, because replay cannot write, spend or reach the network, and a test checks that with the socket and the engine refused.
* Good, because the recording format is one file per investigation, so the sample set is reviewable in git.
* Bad, because the read routes now go through a store interface. Every new read route must use the port, not the engine.
* Bad, because only recorded questions can be asked. A visitor who types another question gets a 404 with the message that it is not in the replay set.
* Bad, because the replay app serves `/docs` when it has no keys (the API's rule: docs are off only when keys are set). This is harmless, since the API is read-only, but it is visible.
* Neutral, because the recordings come from the evidence-first pipeline (step 267), and older runs in `data/runs` are not used.
