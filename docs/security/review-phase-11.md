# Security review: phase 11

Date: 2026-12-24. Scope: the phase 11 changes (injection suite, API authorization tests, supply-chain CI and licence policy, git history scan, threat model, third-party notices, fetch denylist, daily spending cap and kill switch).

## Method

- Read the diff of the API, ingestion, storage, domain, settings and CI changes, with the new files.
- Checked each finding against the code path it names. A finding is reported only when the attack path is concrete.
- Excluded by the review rules: denial of service, rate limiting and resource exhaustion, and findings in documentation or tests.

## Findings

No finding reached the reporting threshold. Nothing needed a code change in this phase.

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
