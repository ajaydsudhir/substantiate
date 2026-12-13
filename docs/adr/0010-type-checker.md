# Keep ty as the type checker, with narrow inline suppressions for library false positives

## Context and Problem Statement

The project uses `ty` for type checking (commit 7, `pyproject.toml`, `[tool.ty]`). The plan keeps it unless Pydantic or LangGraph typing causes many false positives, and then switches to mypy or pyright (commit 40). This decision covers the checker for `src/` and `spikes/`. It does not cover ruff or import-linter.

## Considered Options

* Keep `ty` (version 1.2.0 installed, from the `dev` group in `pyproject.toml`), with inline suppressions for specific false positives
* Switch to mypy
* Switch to pyright

## Decision Outcome

Chosen option: "Keep `ty`", because the evidence from phases 0 to 1 shows a small number of false positives, all of them one rule in one library, and each has a narrow fix. The plan's switch condition, "many false positives in Pydantic or LangGraph typing", is not met.

Facts behind this:

* `ty` 1.0 was released on 1 December 2026. The release post says it is "ready to recommend ... for production use" and adds built-in support for Pydantic, Django, pytest and attrs ([Astral, ty 1.0](https://astral.sh/blog/ty-1.0)). The post reports 14 false positives on the typing conformance suite, down from 224 at the beta. The post calls that suite an imperfect proxy for real code. This ADR does not rely on the conformance figure.
* LangGraph: `ty` rejects a plain `TypedDict` passed to `StateGraph` (`spikes/langgraph_worker.py`, commit 36). The error is `invalid-argument-type`, and the same error happens with no `Annotated` reducer. The code is valid LangGraph usage, so this is a false positive. The fix is one inline suppression with a comment that names the reason.
* LiteLLM: `ty` reported five diagnostics in `spikes/vision_bench.py` (commit 34 and its fix). Four came from LiteLLM's loose union return types. Those were real gaps in the code: the code did not narrow the union before use. The fix was an `isinstance` check and an explicit `getattr` on an optional field, the same pattern `spikes/llm_providers.py` already uses. No suppression was added.
* Pydantic: no false positive was seen in the code written so far. `model_validate_json` calls type-checked once the input was narrowed to `str`.
* Spikes: `[[tool.ty.overrides]]` relaxes only `import-not-found` for `spikes/**`, because heavy optional packages are not installed in CI. Every other rule still applies.

Option 2 and option 3 were rejected. Both would replace a checker that passes on the project's code with another one with no evidence of a better fit. The plan asks for evidence before switching.

### Rules for suppressions

* A suppression names one rule, for example `# ty: ignore[invalid-argument-type]`, and sits on the line it affects.
* The comment states the reason and, if known, the upstream issue. The project does not add a blanket `ignore` or disable a rule for a whole file.
* A suppression needs a note in the commit message that introduced it, so a later review can find it.
* Code that fails only because a library's types are loose is narrowed in the project's code first. A suppression is the last step.

### Consequences

* Good, because the project keeps one checker, with the same configuration in CI, pre-commit and the local `just typecheck`.
* Good, because the one LangGraph false positive is documented where it occurs, and the fix is visible in review.
* Bad, because `src/` will use LangGraph from commit 155. The same `StateGraph` false positive will probably appear there. It must be suppressed in the same narrow way, and the orchestration tests (commit 165) must keep the typed boundary visible.
* Bad, because these findings come from a short history: one spike with LangGraph, and one with LiteLLM. Pydantic is in use only through small schemas. A later false-positive count could differ.

### Drop condition

Switch to mypy or pyright if `src/` needs more than three suppressions for one library, or if a suppression is needed in domain code (`substantiate.domain`), where the rules say the types must be exact. Record the switch in a new ADR, and update `[tool.ty]` and the CI and pre-commit steps in the same commit.
