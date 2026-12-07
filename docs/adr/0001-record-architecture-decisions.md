# Record architecture decisions

## Context and Problem Statement

The project will make choices that are hard to reverse, such as the Python version, the LLM gateway, and the retrieval stack. Code and commit messages record what changed but not why, or which options were rejected. Without a record, the same questions get reopened later.

## Considered Options

* Keep decisions in commit messages and pull requests
* Keep decisions in a wiki or issue tracker
* Keep one numbered Markdown file per decision in the repository, using MADR

## Decision Outcome

Chosen option: "one numbered Markdown file per decision in the repository, using MADR", because it lives with the code, is versioned with the commit that acts on the decision, and needs no extra tool.

Each record goes in `docs/adr/NNNN-title.md`, starting from `0000-template.md`. The record ships in the same commit as the change it describes. Write one only for decisions that are hard to reverse, surprising to a later reader, and involve a real tradeoff. Records are public, so they must not contain secrets or personal details.

### Consequences

* Good, because the reasoning for each decision is kept next to the code
* Good, because rejected options stay visible, so they are not reconsidered without new evidence
* Bad, because each record adds writing effort, and a superseded record must be updated by a new one rather than edited away
