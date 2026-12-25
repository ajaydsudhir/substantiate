# Demo hosting: a paid small VPS for the live demo, a free Space for the replay

**Status: superseded by decision 0016** (recorded in the README decisions table). No paid hosted service is used.

## Context and Problem Statement

The project needs a public demo that a reader can open. The live demo runs the real pipeline: it calls search APIs and paid model providers, and it stores sessions and evidence in Postgres. The replay demo serves recorded investigations from files and calls no model or search API. This decision covers where each one runs. It affects the production compose file (step 225), the deploy workflow (226), the replay mode (231) and the Space (233).

## Considered Options

* Live demo on a small paid VPS with persistent disk, and replay on a free Hugging Face Space
* Free split hosting: a free application host plus a free hosted Postgres
* Oracle Cloud Always Free tier for the whole stack
* Replay only, with no live demo

## Decision Outcome

Chosen option: "Live demo on a small paid VPS with persistent disk, and replay on a free Hugging Face Space", because it is the only option that runs the real pipeline with a database that keeps its data, under a spend cap the owner sets. The replay needs no database and no keys, so it stays free and always on.

Why the other options were rejected:

* Free split hosting: the free tiers of application hosts and hosted Postgres either do not keep data across restarts, cap storage or connections, or sleep after inactivity. Each cold start would break a live investigation, and the terms can change without notice.
* Oracle Always Free: it fits the resource limits, but account reclamation of idle or free instances has been reported, which makes it unsuitable for a portfolio link that must stay up. Its terms are not a stable base for a public demo.
* Replay only: it shows recorded answers and not the running system, so it cannot show that the pipeline works end to end.

Price, RAM and provider are not fixed here. Step 225 compares two or three current offers on the day, and the owner chooses the host and sets the spending alert.

### Consequences

* Good, because the live demo runs the real pipeline with persistent storage.
* Good, because the replay demo stays up if the live one is stopped or abused.
* Good, because the spend cap and the demo keys with low limits bound the cost of the live demo (steps 223, 229).
* Bad, because the live demo costs a fixed monthly amount, and needs someone to watch its spend and uptime.
* Bad, because one VPS is a single point of failure. The replay demo is the fallback.

### Drop condition

Revisit when the chosen host changes its terms or price, when a free tier offers persistent storage with no sleep, or when the live demo is no longer needed.
