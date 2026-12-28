# Limitations

These limits apply to every result in `docs/results`. They are listed by how much
they could change a conclusion, not by how easy they are to fix.

## 1. The judge is measured on a different set

The judge agrees with human labels on 48 of 50 items (0.96, 95% interval 0.87 to
0.99, Cohen's kappa 0.92). Those 50 items come from a public human-labelled set,
not from the ViDoRe answers that the variants produced. Agreement on the variants'
own answers is not measured (`judge.md`). Every accuracy figure here depends on
that unmeasured agreement.

## 2. Accuracy measures coverage of the gold answer

The judge prompt marks an answer correct only when it states the gold answer's
facts. In a sample of 40 failures of B3, 31 were answers that left out gold details
(`errors.md`). A correct but less complete answer counts as wrong. The accuracy
scores therefore rank how much of a long gold answer each variant covers. They do
not rank factual correctness.

## 3. Judge and verifier share a model family

In the primary run the judge and the verifier are both `openai/gpt-6-luna`. The
verifier may agree with the judge for reasons unrelated to correctness. In the
Haiku-verifier run, the verifier is the same model as the generator. No run uses a
judge or verifier from a third family, so this bias is not measured.

## 4. Verifier strictness changes the answer

The verifier's "supported" count depends on whether `partially supports` counts.
On SciVer for gpt-6-luna the strict and lenient readings give 0.200 and 0.629
(`verifier.md`). Any unsupported-citation rate must name the reading. The B3
accuracy also moves with the verifier: 0.300 with gpt-6-luna and 0.260 with
Haiku, the sensitivity run (`significance.md`).

## 5. Dev subsets are small

Dev results use 100 questions for B0 to B3 and 10 for the agents. On 10 questions
a paired comparison cannot exclude a large difference. `significance.md` shows
the intervals. Full-run results (plan commit 207) are not in this directory yet,
so no claim here is a final result.

## 6. One domain for the main results

The main results use ViDoRe V3 finance. The open-benchmark sets from other
domains (HotpotQA, FreshQA, WikiContradict) are out of domain or are loaded
without results yet. Results do not transfer to other domains without a test.

## 7. Web drift and snapshots

Live search results change. Open-web runs record every response and replay them
(`open_web.py`), so a replay is exact, but a recording is one moment's web. Two
recordings of the same question can differ. `open_web.py` can compute a digest
of a recording, but no result file records it yet.

## 8. The gap set is not yet verified

The gap set is drafted from abstracts, and the drafts are not checked by a person
yet (commit 201). Until it is, no result on the gap set can be reported, and the
credibility and corroboration labels cannot be checked against human judgement.

## 9. Costs are under-recorded in places

Entailment checks have no per-item cost. A failed worker's paid call that returns
no reply is not added to the run budget (`cost.md`). Recorded spend is a floor,
not the full bill.

## 10. Single seed for dev runs

Dev results come from one seed. Seed 1 selects the questions and the bootstrap
uses seed 1. Repeated runs with other seeds are not done, so run-to-run variation
is not measured.

## 11. Claim-level support is not established

B3's "Verified" label means passages support the question. It does not mean each
claim in the answer is supported. Claim-level checking needs decomposition, which
is B4 and later (`verification.md`). The label should not be read as a claim-level
guarantee.

## 12. Some dataset licences limit use

UniDoc-Bench is CC BY-NC with GPT-4.1 terms. OmniDocBench is research-only.
MuSciClaims has no licence tag. PAT-Questions has no licence and is not used
(ADR 0007). Results here are scored on these sets only where the ADR allows, and
no data is redistributed.

## 13. Public label check: three benchmarks, one loaded (step 269)

Checked on 2026-12-28 against the Hugging Face and GitHub pages.

* **DeepFact-Bench (loaded).** Released (v1.0.0, MIT). Test split only: 621 sentences from deep research reports, with `human_verdict` labels from domain specialists (381 supported, 157 contradictory, 83 inconclusive). Out of domain: control theory, environment, education, health and construction. The release has no gold evidence, so it scores the verdict only, not retrieval. Loader: `src/substantiate/evaluation/deepfact.py`.
* **SourceBench (not loaded).** The GitHub snapshot has 100 queries, 16 configurations of evaluator scores and stored pages. It has no human source-tier labels. The scores are machine judgements and are not used as labels here.
* **MMDeepResearch-Bench (not loaded).** Released: `MMDR-2025/MMdeepresearch` (MIT) and `anomyousMMDR/MMdeepresearch` (cc-by-4.0), 140 multimodal task prompts. The release has no gold answers or factuality labels, so no output can be scored against it. Using it would need a rubric or a judge, which is a separate step.

## 14. Self-hosted stack: memory and first start (step 272)

Measured on the dev machine (RTX 4050 6 GB, 14 GB RAM) with `docker compose -f compose.prod.yaml up -d --build`:

* Services: Postgres (pgvector), the API image (`substantiate:cpu`, 4.5 GB), and Caddy. The Gradio UI service is gone; the chat frontend is served by the API at `/app`.
* Idle memory after start, embedder loaded: API 931 MB, Postgres 22 MB, Caddy 18 MB. Total about 0.97 GB. Not measured under an investigation load, so peak use is higher.
* First start downloads the embedding model (`Qwen/Qwen3-Embedding-0.6B`, about 1.2 GB) into the `hf-cache` volume. The API answers `/v1/health` only after that download. Later restarts take about 18 s.
* The stack runs on CPU. The embedder is CPU-bound in the image; GPU use needs the separate CUDA build.
* Caddy issues a certificate for `DEMO_DOMAIN`. With the default `localhost`, the certificate is from Caddy's internal CA, so browsers show a warning until the user trusts it.
