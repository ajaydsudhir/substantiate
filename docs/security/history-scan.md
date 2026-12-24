# Git history secret scan

Scanned on 2026-12-24 with gitleaks v8.30.1 (the version pinned in `.pre-commit-config.yaml`), using the repository's `.gitleaks.toml`.

## Command

```
gitleaks detect --source . --config .gitleaks.toml --log-opts="--all" --redact
```

Run in the official container image, so no local install was needed.

## Scope

- All refs (`--all`): 233 commits scanned by gitleaks.
- `git rev-list --all --no-merges` lists 235 commits. The two commits gitleaks did not count are empty commits (no file changes): `9d76459` and `50b6044`. Neither can hold a secret.
- 0 merge commits. 12 tags.

## Result

No leaks found.

## Other checks

- `.env` has never been committed: `git log --all -- .env` returns no commits. `.env` is listed in `.gitignore`.
- `.env.example` holds names only. Every value is empty, except a database URL built from the other variables.
- Every path that has ever been committed was listed and reviewed. No key, credential or token file appears among them.
- The configured allowlist has one entry: a SHA-256 request-cache key in `tests/llm/test_replay.py`. It is a hash, not a credential.

## Limits

- gitleaks matches known credential patterns and high-entropy strings. It does not prove the absence of a secret that matches no pattern.
- The scan covers committed history only. Ignored files such as `.env` on a developer machine are outside its scope.
- The pre-commit hook blocks new secrets at commit time. Re-run this scan before any change of repository visibility.
