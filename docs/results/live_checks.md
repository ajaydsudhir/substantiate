# Live checks with owner keys (step 275)

Run once on the final code with the `live` marker: `uv run pytest -m live`. Keys were read from the git-ignored `.env`. Cap: USD 0.25, approved by the owner (plan section 10).

Result of the run (2026-12-29): 8 passed, 1 skipped, 1410 deselected.

| Test | Provider | Result |
|---|---|---|
| `tests/llm/test_live_litellm.py` | Anthropic (`claude-haiku-5-5`) | Passed: schema-valid verdict, cost and tokens reported |
| `tests/llm/test_live_batch.py` | OpenAI batch API | Passed: one batch submitted and retrieved. Not waited on (batches take up to 24 h) |
| `tests/ingestion/test_embedding.py` | Local Qwen3-Embedding on GPU | Passed: normalised 1024-d vectors |
| `tests/retrieval/test_live_tavily.py` | Tavily | Passed: one basic search parsed |
| `tests/retrieval/test_live_github.py` | GitHub | Passed: repository search and README |
| `tests/retrieval/test_live_crossref.py` | Crossref | Passed: query and DOI lookup |
| `tests/retrieval/test_live_arxiv.py` | arXiv | Passed: keyword search |
| `tests/retrieval/test_live_openalex.py` | OpenAlex | Passed on the second run. The first run in this session failed; the cause was not recorded (possibly a transient network or rate error) |
| `tests/retrieval/test_live_semantic_scholar.py` | Semantic Scholar | Skipped: `SEMANTIC_SCHOLAR_API_KEY` is not in `.env`, and the shared no-key pool returned 429. Step 230's live check is still open until a key is added |

## Gaps

- No live completion test exists for OpenAI or Gemini. The plan asked for one question per provider in use. Only the Anthropic completion and the OpenAI batch submission are covered.
- Spend is not recorded. The tests do not print cost, so the amount must be read from the provider dashboards. Anthropic: one completion. OpenAI: two batches were submitted (one per run), each with one item. The batches are billed when processed.
- The seeded-origin sample run from step 239 was already run on 2026-12-27 (spend USD 0.0038, recorded in the plan). It is not repeated here.
