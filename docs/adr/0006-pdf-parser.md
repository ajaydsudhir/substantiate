# Use Docling as the PDF parser, with Marker ruled out for the public demo

## Context and Problem Statement

Ingestion (phase 5, commit 94) needs a parser that turns PDFs and page images into text, tables and layout regions, for evidence with locations. The parser must be compatible with this repository's MIT licence and with serving a public demo. This decision covers the parser behind the ingestion interface. It does not cover OCR for image-only pages (ADR 0007) or the vision model for figures (ADR 0008).

## Considered Options

* Docling (`docling`, IBM Research)
* Marker (`marker-pdf`, Datalab)
* pdfplumber, with pypdfium2 for text
* PyMuPDF (AGPL-3.0 or commercial), not tested because of its licence
* MinerU, not evaluated for quality. Licence checked in step 32: the code is Apache-2.0 with added terms, but the MinerU2.5 model weights are AGPL-3.0. A public demo that serves the weights would fall under AGPL, so MinerU is excluded for the demo. See `spikes/README.md` section 32

## Decision Outcome

Chosen option: "Docling", because it matched Marker's text quality on OmniDocBench within a few points, ran about twice as fast on the same images, and has a licence chain that allows a public demo. Its code is MIT, and its model artifacts are CDLA-Permissive-2.0 and Apache-2.0.

Evidence is from the comparison in commit 30 (`spikes/pdf_parser_bench.py`, `spikes/README.md` section 30), run on 2026-12-11 on an RTX 4050 6 GB. Each parser ran in its own process, so peak memory is per parser. Track A used 20 OmniDocBench page images with tables. Track B used 30 PDF pages from ViDoRe V3 (finance and computer science) and two arXiv papers, with no gold text.

| Parser | Track A edit distance (lower is better) | Track A table token recall | Track A s per page | Track B tables found | Track B s per page | Peak RSS (MiB) |
|---|---|---|---|---|---|---|
| Docling | 0.569 | 0.914 | 17.3 | 10 | 1.00 | 6455 (A), 3166 (B) |
| Marker | 0.537 | 0.923 | 38.3 | 19 | 14.06 | 903 (A), 1350 (B) |
| pdfplumber | not applicable (no text layer on images) | | | 2 | 0.07 | 128 (B) |
| pypdfium2 | not applicable (no text layer on images) | | | 0 | 0.05 | 51 (B) |

Marker's edit distance and table recall are slightly better, but the gap is small on 20 pages and one run. Docling is faster on both tracks, and its licence chain is permissive.

### Why Marker is ruled out

Marker's code is Apache-2.0, but its model weights are under a modified AI Pubs OpenRAIL-M licence. The README states it is free for research, personal use and startups under $5M in funding or revenue, and that other commercial use needs a paid deal. A public demo may fall outside that. The weights also run through a vLLM container, which needs about 5.6 GB of GPU memory and stalled once during the spike (see the spike notes). That is a deployment cost the demo host would have to carry.

### Why pdfplumber and pypdfium2 are not chosen

Both need a PDF text layer. They returned no text for image-only pages, so they cannot cover benchmark pages that come as images (ADR 0007 decides how many do). They are fast and small, so they stay an option for born-digital PDFs if the demo host cannot run Docling.

### Consequences

* Good, because the chosen parser's code and models can ship in a public demo under permissive licences. Per-model licences are checked in the spike and must be re-checked before the demo release (phase 12).
* Good, because Docling is faster per page than Marker on both tracks, and it handles text, tables and images on the same pipeline.
* Bad, because Docling's peak memory was 6455 MiB on the image track and 3166 MiB on the PDF track. A 4 GB demo host may not fit it. The demo host choice (commit 194, 4 to 8 GB RAM) must include a memory measurement with Docling.
* Bad, because the CPU speed of Docling is not measured. The GPU run used CUDA for layout and tables, but RapidOCR ran on CPU, so OCR-heavy pages are slow on a CPU-only host.
* Bad, because the quality comparison has 20 image pages and 30 PDF pages without gold text. Track B table counts are not verified by hand yet. The result may change on a larger set.
* Neutral, because ingestion sits behind the parser interface (commit 94), so a later switch to Marker or a PDF-only parser costs one adapter, not a rewrite.

### Drop condition

Replace Docling if a measured run on the demo host shows it cannot stay within that host's memory, or if a hand check of the Track B tables finds that Docling misses more tables than Marker on the same pages. In either case, first test pdfplumber on born-digital PDFs and record the result before any further change.
