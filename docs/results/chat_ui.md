# Chat frontend browser check (step 262)

Date: 2026-12-27. Automated, run against the real API with the stored-evidence pipeline
(scripted models, no provider calls). Headless Chromium 1259 from the Playwright cache.

Command (needs the test database and a Chromium binary):

```bash
SUBSTANTIATE_TEST_DATABASE_URL=postgresql+psycopg://test:test@127.0.0.1:55432/substantiate_test \
SUBSTANTIATE_CHROME_PATH=/path/to/chrome \
uv run pytest -q tests/browser
```

Result: 1 passed.

| Check | Result |
|---|---|
| Page loads at `/app/`; access key typed in the field; keys saved to `sessionStorage` only | Pass. `localStorage.length` is 0 |
| Question asked through the page; status goes to `answered` | Pass. Answer shows with `[strong]` status |
| Answer, status bar, confidence (`high`), cost bar, gaps | Pass. The test run set no cap, so the cost bar reads `0.030000 USD (no cap recorded)` |
| Trace list | Pass. Seven stages from interpret to answer |
| Claim icon opens its evidence list | Pass for the one claim in this run; each evidence item is a button |
| Evidence text with HTML shows as text | Pass. The excerpt `<img src=x onerror=...>` is visible as text; no `img` is built from it; `window.__xss` stays unset |
| Page image with the evidence box | Pass. Page image loads (`naturalWidth > 0`) and one red box is drawn. The page image is a synthetic blank PNG |
| One evidence icon per claim | Pass for this run (icons equal claims) |

Screenshot: `chat_ui.png` (full page, written by the test).

Not covered here:
- Escaping of answer text itself. The same `textContent` path renders it, and a static test (`tests/api/test_chat_frontend.py`) rejects `innerHTML`, `outerHTML`, `insertAdjacentHTML`, `document.write` and `eval`.
- Several claims in one run, and a claim whose evidence has no page image.
- Mobile layout and screen readers.
- Live provider calls: none made.
- Replay mode (step 266).

## Review panel browser check (step 263)

Date: 2026-12-28. Automated, same setup as above: real API, scripted models, test database.
The test `test_review_panel_shows_a_pause_and_takes_a_selection_then_a_confirmation` ticks
"Ask me to review conflicts", asks, and the manual's passage is labelled `contradicts`
(`ConflictReplies` in `tests/conftest.py`), so the run pauses.

| Check | Result |
|---|---|
| One pause: panel shows "conflicting evidence" with at least two candidates | Pass |
| One selection: "Use" on the supporting candidate sends one `select` action | Pass. Run resumed and paused again for sufficiency (`stalled`) |
| One confirmation: "Confirm sufficient" on the claim sends one `confirm` action | Pass. Run answered; panel hidden |
| Request log for the run | `ask` 202, pause `conflict`, decisions 202, pause `stalled`, decisions 202, answered. No 409 |

Not covered: a human reviewer looking at the panel, the "Drop" and "Ask for more" buttons in a
browser, and the review panel on mobile widths. The review test writes no screenshot; `chat_ui.png` is from the first test.
