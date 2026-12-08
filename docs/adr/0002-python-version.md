# Use Python 3.14 for the application and its tooling

## Context and Problem Statement

The project pins Python 3.14.10 in `.python-version` and requires `>=3.14.10` in `pyproject.toml`. Python 3.14 is recent, so some dependencies could lack 3.14 builds. The phase 1 risk table names the response: fall back to 3.13 for the application if a dependency blocks 3.14. This decision sets the interpreter for the app, the tests, CI and the spikes, so it is hard to reverse. Spikes that need separate environments, such as PaperQA2 and vLLM, are not covered by it.

## Considered Options

* Python 3.14 (3.14.10, pinned)
* Python 3.13

## Decision Outcome

Chosen option: "Python 3.14", because no planned dependency lacks a 3.14 build, the locked environment already runs on 3.14.10, and choosing 3.13 would give up the newer interpreter without any blocker to justify it.

Evidence, checked on 2026-12-08:

* **Release status:** the official devguide lists both 3.13 and 3.14 with status "bugfix". Neither version is end-of-life, so support does not favour 3.13.
* **Wheels for 3.14:** for each of the 33 packages in the planned stack (the app and LLM libraries, search and PDF libraries, and the test and lint tools), PyPI has at least one wheel usable on Linux x86_64 or any platform for 3.14. This is a metadata check, not a runtime test.
* **Runtime:** the locked environment runs on 3.14.10. Verified in commit 21: torch 2.15.0 with CUDA 13.2 sees the RTX 4050, and pytest, ruff, ty, import-linter, pre-commit, pydantic-settings and structlog run.
* **Components outside this interpreter:** PaperQA2 needs Python 3.11 or later and runs in its own environment (commit 39). vLLM runs in a container (commit 26). Neither constrains the application's Python version.

### Consequences

* Good, because one interpreter serves the app, CI and the spikes, and `.python-version`, `requires-python` and the CI workflow already agree.
* Good, because a choice of 3.13 is still possible later, if a real blocker appears.
* Bad, because some dependencies may ship 3.14 builds later than 3.13 builds, and a new interpreter may have bugs that older ones do not.
* Bad, because the PyPI check cannot show runtime problems. The spikes that use the LLM and PDF libraries (commits 23, 26, 30, 39) are where a blocker would show up. If one does, record a new ADR that supersedes this one, and do not edit this record.
