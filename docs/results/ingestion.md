# Ingestion spot-check (UniDoc finance, 5 documents)

Method: 5 UniDoc finance PDFs drawn with seed 7 from the 621 in the archive, parsed with `parse_pdf` (Docling, CPU). No DB involved. Script kept outside the repo.

## Automated checks (after fixes, all 1310 elements)

| Check | Result | Threshold |
|---|---|---|
| Documents / pages | 5 / 55 | - |
| Elements (text / table cells / figure) | 1310 (411 / 882 / 17) | - |
| Empty text | 0 | 0 |
| Page out of range | 0 | 0 |
| Missing bbox | 0 | 0 |
| Elements without section path | 340 | honest: no heading above them |
| Chunked units | 1318 | - |
| Figures not stored (no caption) | 43 of 60 sampled | see Decisions |
| Duplicate-hash and over-1200 checks | not re-run after fixes | - |

## Hand check (30 random elements, seed 11), re-checked after fixes

**Who checked:** human-checked

Result: text correct 27, partial 1, wrong 1, not stored 1. Section correct 30 (rows 16 and 23 have no section, which is correct).

| # | Doc | Page | Modality | Section (after fix) | Text (after fix, first 90 chars) | Text check | Section check |
|---|---|---|---|---|---|---|---|
| 1 | 4702442 | 4 | text | 5. TAX | Hong Kong profits tax has been provided at the rate of 16% (2001: 16%) on the estimated as | ok | ok |
| 2 | 4702442 | 6 | table | (a) Business segments | 38,502 | ok | ok |
| 3 | 4702442 | 8 | text | Release of personal guarantees and legal charges | The Group has received written consent, in principle, from its bankers to the effect that  | ok | ok |
| 4 | 4702442 | 4 | text | 4. FINANCE COSTS | Finance costs represents interest on bank loans and overdrafts wholly repayable within fiv | ok | ok |
| 5 | 4702442 | 2 | table | RESULTS | HK0.67 cent | ok | ok |
| 6 | 4702442 | 6 | table | (a) Business segments | 659 | ok | ok |
| 7 | 7689976 | 17 | table | 4. Simultaneity and causality | -5.5 | WRONG: stored -5.5, PDF shows 5.5 (text-layer artefact, not fixed) | ok |
| 8 | 7689976 | 17 | table | 4. Simultaneity and causality | Total REER change (%) | ok | ok |
| 9 | 4702442 | 4 | table | 3. PROFIT FROM OPERATING ACTIVITIES | HK$'000 | ok | ok |
| 10 | 4702442 | 12 | text | COMPARISON OF BUSINESS OBJECTIVES WITH ACTUAL BUSINESS PROGRESS | The share of the Company was listed on GEM on 21 May 2002. According to the statement of b | ok | ok |
| 11 | 4702442 | 7 | table | (b) Geographical segments | 1,808 | ok | ok |
| 12 | 4702442 | 7 | table | (b) Geographical segments | 1,603 | ok | ok |
| 13 | 7689976 | 17 | table | 4. Simultaneity and causality | 3.3 | ok | ok |
| 14 | 7689976 | 1 | text | 1. Introduction | The crisis that has immersed the Eurozone since late 2009 is sometimes seen as vindicating | ok | ok |
| 15 | 4702442 | 1 | text | CHARACTERISTICS OF THE GROWTH ENTERPRISE MARKET (''GEM'') OF THE STOCK EXCHANGE OF HONG KO | This announcement, for which the directors of FX Creations International Holdings Limited  | ok | ok |
| 16 | 5799744 | 3 | table | - | 3 | ok | ok: no section (letterhead no longer used) |
| 17 | 7689976 | 10 | table | 3. Sources of misalignments and the asymmetry problem | Total REER EU/U* | ok | FIXED: was '2009', now section 3 |
| 18 | 4779166 | 7 | figure | - | NOT STORED | FIXED: no caption, so not stored as text (see Decisions) | ok |
| 19 | 4702442 | 4 | table | 5. TAX | Tax charge for the year | ok | ok |
| 20 | 4702442 | 9 | table | Contingent liabilities | 239 | ok | ok |
| 21 | 4779166 | 5 | table | Nexus North American Equity Fund | Fund | ok | ok |
| 22 | 4702442 | 7 | table | (b) Geographical segments | Hong Kong, 2002 | PARTIAL: header 'Hong Kong, 2002' vs 'Hong Kong, SAR' (not fixed) | ok |
| 23 | 5799744 | 5 | table | - | Interest Paid on Car loans | ok | ok: no section (letterhead no longer used) |
| 24 | 4702442 | 5 | text | 6. DIVIDEND | A special dividend was paid by a subsidiary of the Group to its then shareholders prior to | ok | ok |
| 25 | 4702442 | 10 | table | Business segments | 973 | ok | ok |
| 26 | 4702442 | 7 | table | (b) Geographical segments | 2,333 | ok | ok |
| 27 | 4702442 | 10 | table | Business segments | 5,920 | ok | ok |
| 28 | 7689976 | 10 | table | 3. Sources of misalignments and the asymmetry problem | 6.9 | ok | FIXED: was '2009', now section 3 |
| 29 | 4702442 | 7 | table | (b) Geographical segments | 8,903 | ok | ok |
| 30 | 4779166 | 4 | text | Canadian Equities | Nexus's Canadian stocks were up 0.7% in the quarter and up 6.8% over the last twelve month | ok | ok |

## Issues

1. **Sign error in one table cell (row 7), not fixed.** The PDF text layer holds a `\x04` glyph before `5.5` on the Finland row. That glyph renders invisibly. Docling copies the text layer, so the element reads `-5.5`. The rendered page shows `5.5`. This is a source-PDF artefact. Fixing it needs a visual check against the page image.
2. **Header fragment (row 22), not fixed.** The cell `Hong Kong, 2002` is a fragment of the two-line header `Hong Kong, SAR`.
3. **Figures without a Docling caption are not stored (fixed by removing the misattribution).** Figure text is now the Docling caption only. Previously the nearest body paragraph was used, which stored unrelated text as chart evidence (row 18). Now 43 of 60 sampled figures have no caption and are not stored. Their page images remain in the page store, but the vision path cannot reach them. See Decisions.
4. **Section headings fixed.** Number-only headings (`2009`) and running headers in the top 15% of at least two pages (letterheads) are dropped by `noise_headings` in `pdf.py`. Real repeated headings such as `(a) Business segments` are kept.
5. **Duplicate text across sources.** Table cells repeat short values such as `-` and `%`. `content_hash` is globally unique. `evidence_occurrences` records each place, but the stored row shows the first place only.
6. Image-only pages (RapidOCR returned empty result) produce no text. They are routed to the vision path (ADR 0007).
7. **Lineage collapse (found during the full UniDoc run, fixed).** The UniDoc origin held a `#finance/<id>.pdf` fragment. The lineage rule drops fragments, so all 114 documents became one source. Fixed by making the origin a path (`.../finance/<id>.pdf`), with a regression test. The UniDoc rows were deleted and re-ingested: 114 documents, 0 failed, 26,060 evidence rows, 122 sources in total.
8. **Unit count drift between runs (not explained).** The two full UniDoc runs differ by one unit in 4 of 114 documents (38,317 vs 38,313 units). Parsing one affected PDF twice in one process gave the same elements. Cross-process parser nondeterminism (for example RapidOCR) is the likely cause and is not confirmed.

## Decisions needed

- Uncaptioned figures: store them with a placeholder that carries the crop hash (keeps the vision path, unique per image), or keep them out of evidence until the vision description exists?
- Row 7 sign and row 22 fragment: accept as known source errors, or add a visual cross-check step?
