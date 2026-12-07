## Summary

<!-- What changes and why. Link the related issue if there is one: "Closes #123". -->

## Type of change

- [ ] Feature
- [ ] Fix
- [ ] Refactor (no behaviour change)
- [ ] Tests only
- [ ] Documentation only
- [ ] CI or build
- [ ] Dependency update
- [ ] Other:

## Checklist

- [ ] **Tests:** new or changed behaviour has tests, and `just test` passes.
- [ ] **Checks:** `just lint` and `just typecheck` pass. Import contracts hold.
- [ ] **Cost impact:** this PR adds no paid model or API calls, or the expected cost is stated below.
- [ ] **ADR:** a decision record is added in `docs/adr/`, or this change does not need one.
- [ ] **Docs:** README, `docs/development.md` or an ADR is updated where behaviour or setup changed.

## Project-specific checks

- **Live tests** (`-m live`, real providers): run / not run / not applicable. If run, state the cost.
- **Dependencies:** `pyproject.toml` or `uv.lock` changed? If yes, say which package and why.
- **Database schema or migration** changed? yes / no.
- **Security-sensitive:** touches fetched content, model output handling, authentication, or the prompt-injection guards? yes / no. If yes, describe the review.
- **Breaking change** for the API, the configuration or a stored format? yes / no. If yes, describe the migration.

## How it was tested

<!-- Commands run and their results, or the reason a check was not run. -->

## Expected cost (if any)

<!-- Model calls, tokens, or API quota this change adds, with an estimate. -->
