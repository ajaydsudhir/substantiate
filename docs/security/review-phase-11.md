# Security review: phase 11

Date: 2026-12-24. Scope: the phase 11 changes (injection suite, API authorization tests, supply-chain CI and licence policy, git history scan, threat model, third-party notices, fetch denylist, daily spending cap and kill switch).

## Method

- Read the diff of the API, ingestion, storage, domain, settings and CI changes, with the new files.
- Checked each finding against the code path it names. A finding is reported only when the attack path is concrete.
- Excluded by the review rules: denial of service, rate limiting and resource exhaustion, and findings in documentation or tests.

## Findings

Correction: the first version of this review said no finding needed a code change. That was wrong. A second review of the same scope found six security issues, and they are fixed in code and tests:

1. A question could be asked and the session closed while the run was still going, so its cost fell out of the daily total. Closing is now refused while a question runs (`409`).
2. The API could start without keys. Production now refuses to start without `API_KEYS`, and keys must be at least 32 characters.
3. Failed key checks were not limited, and the open-mode rate limit trusted the `X-API-Key` header. Failed checks are now limited per client address, and open mode ignores the header.
4. The body limit did not count chunked or unauthenticated bodies. It now counts bytes read, before the key check.
5. Any valid key could read any investigation. Investigation reads now require the session id of that investigation (`X-Session-ID`).
6. `/docs` and `/openapi.json` were served without a key. They are off when keys are set.

Design and correctness findings from the same review (dispatch re-search, the citation check, unwired workers, spend accounting, ingestion) are tracked in phase 12 of the plan, and the limits are listed in the README.

Checked and not reported:

- **Kill switch and daily cap.** Both sit behind the API key check and the rate limit. The kill switch is checked before the session lookup. The daily cap reads only server-side state, and its clock is the server clock.
- **Denylist.** The host used for the match is the host the resolver uses. Subdomains are matched, and look-alike names are not. The check runs on every redirect hop.
- **Prompt guards.** Each new untrusted value passes through `neutralise()`. Template text is unchanged, so prompts without the tags are byte-identical.
- **CI and recipes.** The supply-chain job interpolates only values from `uv.lock` and tool output. It uses no secrets.
- **Licence script.** Reads one local JSON file. Its exit status is the only output it produces.

## Known limits, recorded rather than fixed

- The admission lock and the daily cap hold for one process. Several workers would each enforce the cap alone.
- A failed run is counted at its full per-run cap, because its spend is not recorded.
- Accepted advisories, with reasons in `.github/workflows/ci.yml`: `orjson` (PYSEC-2026-4403 to 4406), `pillow` (CVE-2026-137940), `transformers` (CVE-2026-145808). Each has no fixed release the lock can take. These are risk acceptances and need owner approval.
- The judge prompt is not tagged, to keep recorded results reproducible. Evaluation integrity is open to a crafted answer.
- The denylist is empty. Entries need a reason and a source.
- Copies of one text on different origins count as separate sources.

See [threat-model.md](../threat-model.md) for the full list of residual risks.
