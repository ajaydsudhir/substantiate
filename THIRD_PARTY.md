# Third-party software, models and datasets

This file lists what Substantiate depends on and the terms that apply to it. It is a notice, not legal advice. Each entry links to the place where the decision was recorded.

Substantiate's own code is under the MIT licence (see [LICENSE](LICENSE)).

## Software dependencies

The image pins 238 packages: the `app` and `ml` dependency groups, without the CUDA wheels that the CPU image leaves out (`uv export --locked --group app --group ml`, with the `nvidia-`, `triton` and `cuda-` names removed, as in CI). The policy and the check are in [ADR 0014](docs/adr.md) and `scripts/check_licences.py`. The check runs in CI and as `just supply-chain`.

Most shipped packages are under MIT, BSD or Apache-2.0 licences. Three licence families need a note:

| Package | Licence | Note |
|---|---|---|
| `psycopg`, `psycopg-binary` 3.3.10 | LGPL-3.0-only | Used unmodified as a library. Accepted in ADR 0014 |
| `certifi`, `orjson`, `tqdm`, `meteorjson` and others | MPL-2.0 (weak copyleft, per file) | No change to their files. `orjson` also offers Apache-2.0 or MIT |
| `huey`, `skops`, `zss` | MIT, MIT, BSD-style | Metadata reports UNKNOWN. Checked against the licence file in each source distribution |

No package in the shipped set is under GPL or AGPL. The check fails if one is added.

Frontend (npm, not in the Python table): `pdfjs-dist` 6.5.438, Apache-2.0, pinned exact. Loaded lazily to render uploaded PDF passages; the worker file ships as a separate asset.

Known vulnerabilities in three shipped packages have no fixed release that the lock can take. They are listed with their reasons in the CI workflow and in [docs/threat-model.md](docs/threat-model.md).

The packages the development tools need (for example `pytest`, `ruff`, `ty`, `import-linter`) are not shipped and are not in this table.

## Parser libraries

The libraries that read uploads (phase 2). Licences come from each package's metadata. Only packages the project code imports are listed here; their own dependencies are covered by the software table above.

| Library | Version | Licence | Reads |
|---|---|---|---|
| docling, docling-core | 2.159.2, 2.110.0 | MIT | PDF layout and tables ([ADR 0006](docs/adr.md)) |
| pypdfium2 | 5.10.1 | BSD-3-Clause, Apache-2.0 | PDF page rendering |
| python-docx | 1.2.0 | MIT | DOCX |
| python-pptx | 1.0.2 | MIT | PPTX |
| openpyxl | 3.1.5 | MIT | XLSX |
| pyyaml | 6.0.5 | MIT | YAML |
| defusedxml | 0.7.1 | PSF License | XML and XBRL, with DTDs refused |
| pydicom | 3.0.2 | MIT | DICOM headers (off by default; policy in `docs/security/sensitive-data.md`, kept local) |
| tree-sitter, tree-sitter-javascript, tree-sitter-typescript | 0.26.1, 0.25.0, 0.23.2 | MIT | Code chunks for JavaScript, TypeScript and TSX |
| google-genai | 2.34.0 | Apache-2.0 | Audio transcription through the Gemini API |
| cryptography | 50.0.2 | Apache-2.0 OR BSD-3-Clause | AES-GCM encryption of stored uploads |

**ffmpeg** is a system program, not a Python package, and is not in the lock or the image. Video audio is extracted by running it as a separate process; nothing is linked. The copy on the dev host is built with `--enable-gpl` and `libx264`, so that build is GPL-2.0 or later. If the image ever bundles ffmpeg, record the licence of that build here first.

## Models

Models are downloaded at run time or from their own hosts. Their weights are not stored in this repository.

| Model | Used for | Licence | Source |
|---|---|---|---|
| Qwen3-Embedding-0.6B | Dense retrieval embeddings | Apache-2.0 | [ADR 0005](docs/adr.md) |
| bge-reranker-v2-m3 | Cross-encoder reranking | Apache-2.0 | [ADR 0005](docs/adr.md) |
| bge-m3, multilingual-e5-large-instruct | Embedding comparison only (spike) | MIT | [ADR 0005](docs/adr.md) |
| Docling models | PDF layout and table parsing | CDLA-Permissive-2.0 and Apache-2.0 | [ADR 0006](docs/adr.md) |
| Marker model weights | Spike comparison only; not used at run time | Modified OpenRAIL-M | [ADR 0006](docs/adr.md) |
| MinerU model weights | Not used | AGPL-3.0 | [ADR 0006](docs/adr.md) excludes it |
| Hosted models (Anthropic, OpenAI, Google Gemini) | Generation, verification, vision | Each provider's terms | [ADR 0003](docs/adr.md), [ADR 0008](docs/adr.md) |
| Qwen3-VL 8B, hosted on DeepInfra | Vision comparison only (open decision D1) | Not yet checked for this project; the hosted service has its own terms | [ADR 0008](docs/adr.md) |

Hosted model outputs are subject to the provider's terms. The project does not redistribute them as a model.

## Datasets

Datasets are not redistributed in this repository. Download scripts fetch them from their hosts, and each dataset is read from a local copy. Terms recorded in [ADR 0007](docs/adr.md) and the adapter docstrings:

| Dataset | Licence or terms | How it is used |
|---|---|---|
| SciVer | CC BY 4.0 | Verifier calibration |
| SciClaimEval | Per sample: most CC BY 4.0; some non-commercial or share-alike | Verifier evaluation. Non-commercial samples are excluded from the public demo |
| QASPER | CC BY 4.0 | Evidence retrieval and answer evaluation |
| WikiContradict | MIT | Contradiction evaluation |
| HotpotQA | CC BY-SA 4.0 | Out-of-domain supplementary adapter |
| FreshQA | Code Apache-2.0; data has no licence and the maintainers ask for a dated snapshot | Temporal evaluation. Snapshot kept, not redistributed |
| UniDoc-Bench | CC BY-NC 4.0, with a clause on models that compete with OpenAI | Offline evaluation only. Needs a Hugging Face token |
| MMDocRAG | Listed as Apache-2.0 on the card, CC BY-NC 4.0 upstream | Treated as the stricter reading: offline evaluation only |
| OmniDocBench | Research use only | Parser comparison only |
| SciFact | Evaluation only | Verifier calibration |
| ViDoRe V3 | Per document; checked before reuse | Retrieval and evidence location |
| PAT-Questions | No licence | Not used |
| MuSciClaims | No licence tag | Loader only; no scored pairs |

Responses from the public demo quote short passages from sources. Before any recording is published, check the source's terms. Non-commercial sources stay out of the public demo, as ADR 0007 states.

## Search and scholarly services

Search and metadata are read through the public APIs of Tavily, Brave Search, Exa, arXiv, OpenAlex, Crossref, Semantic Scholar and GitHub. Only one web search provider is used per run: Tavily first, then Brave, then Exa, chosen by which key is set. Their terms of use apply, including rate limits and attribution. Stored responses serve evaluation and replay only.

## Live data connectors (phase 8)

Each row is a live connector in `src/substantiate/sources/catalog.py`. "Verified" means the terms page was read in this work; "NOT VERIFIED" or "to be verified" means it was not, and the owner must confirm before public release. Keyed sources run only when their key is set. No key is stored in this repository.

| Source | Access | Rate limit | Licence or terms (as read) | Terms page | Date checked |
|---|---|---|---|---|---|
| SEC EDGAR | identifier | 10/s | Public information that may be copied (sec.gov/privacy.htm). SEC seal and logos excluded. | <https://www.sec.gov/privacy.htm> | 2026-12-31 |
| FRED | key | 1/s | Free with attribution to FRED. Series with a copyright notice have third-party restrictions. The FAQ limits use to personal, non-commercial purposes. | <https://fred.stlouisfed.org/legal/> | 2026-12-31 |
| Alpha Vantage | key | 0.0833333/s | Personal, non-commercial research use (terms section 2). Commercial use, including giving other people access to the data, needs a separate agreement. This project uses it for private research only. | <https://www.alphavantage.co/terms_of_service/> | 2026-12-31 |
| Polygon (Massive) | key | 0.0833333/s | Individual terms cover personal use. Business use and market-data display fall under stricter terms that this project has not accepted. Private research use only. | <https://massive.com/individuals-terms-of-service> | 2026-12-31 |
| Financial Modeling Prep | key | 1/s | Personal, non-business, non-commercial use only. Public display, distribution and derivative works need FMP's prior written approval. Private research use only. | <https://site.financialmodelingprep.com/terms-of-service> | 2026-12-31 |
| World Bank | keyless | 2/s | Non-commercial use with attribution to the World Bank Group; no derivative or commercial use of the Materials; reasonable request volume. Private research use only. | <https://www.worldbank.org/en/about/legal/terms-of-use-for-datasets> | 2026-12-31 |
| European Central Bank | keyless | 2/s | Free use if the information appears accurately and the ECB is cited. Modifications must be stated. Private research use in this project. | <https://www.ecb.europa.eu/services/disclaimer/html/index.en.html> | 2026-12-31 |
| Eurostat | keyless | 2/s | Reuse free with the source credited, a disclaimer that Eurostat is not responsible for the reuse, and a statement of any modification (Decision 2011/833/EU). | <https://ec.europa.eu/eurostat/help/copyright-notice> | 2026-12-31 |
| openFDA | keyless | 4/s | General openFDA data is CC0; attribution optional. Some data is not public domain (GMDN device content, not used here). Adverse-event counts are spontaneous reports. | <https://open.fda.gov/terms/> | 2026-12-31 |
| RxNav (RxNorm) | keyless | 10/s | No licence needed for the RxNorm API; free of charge; credit statement; NLM name and logo not used to endorse products. Full RxNorm downloads need a UMLS licence and are not used. | <https://lhncbc.nlm.nih.gov/RxNav/TermsofService.html> | 2026-12-31 |
| MedlinePlus | keyless | 2/s | Free; no registration or licence. Attribution: information from MedlinePlus.gov. No logo or endorsement. Some images may not be redistributed (images not used). | <https://medlineplus.gov/connect/service.html> | 2026-12-31 |
| WHO Global Health Observatory | keyless | 2/s | Royalty-free use and distribution subject to the attribution in the data metadata. No use of WHO's name or emblem without written approval. The OData API is reported as deprecated; check before release. | <https://www.who.int/about/policies/publishing/data-policy/terms-and-conditions> | 2026-12-31 |
| CourtListener | key | 0.08/s | US judicial opinions are generally public domain. The token is personal and must not be shared. Attribute CourtListener (Free Law Project); do not imply endorsement. Private research use only until a public-release review. | <https://www.courtlistener.com/terms/> | 2026-12-31 |
| eCFR (Code of Federal Regulations) | keyless | 1/s | Most CFR text is US government work (public domain); reprinted material may keep its own copyright. The eCFR is not an official legal edition. Terms page not read directly; checked from secondary sources. | <https://www.ecfr.gov/reader-aids/ecfr-developer-resources> | 2026-12-31 |
| EUR-Lex (CELLAR) | keyless | 1/s | Reuse free of charge subject to copyright conditions (Commission Decision 2011/833/EU). Attribution wording not confirmed: decision text not read. | <https://eur-lex.europa.eu/content/help/data-reuse/reuse-contents-eurlex-details.html> | 2026-12-31 |
| GovInfo (GPO) | key | 2/s | api.data.gov key required. US government publications are generally public domain (17 U.S.C. 105); contractor and third-party material may be copyright. Cite GPO and govinfo. 36,000 requests an hour per GPO. | <https://www.govinfo.gov/features/api> | 2026-12-31 |
| npm registry | keyless | 1/s | Public registry APIs may be used and data replicated; licence information is as published by each package. No numeric limit: avoid unreasonable volume. Security data not used. | <https://docs.npmjs.com/policies/open-source-terms> | 2026-12-31 |
| PyPI | keyless | 1/s | API use allowed; scraping not. The Acceptable Use Policy says PyPI is primarily for installing and running code, not research: private research use until reviewed. Licence in each package's metadata. | <https://policies.python.org/pypi.org/Acceptable-Use-Policy/> | 2026-12-31 |
| crates.io (Rust packages) | keyless | 1/s | Index and CDN have no rate limit. API: at most 1 request per second and a User-Agent naming the application. Usage policy forbids bulk automated activity. Licence is per crate and not in search results. | <https://crates.io/policies> | 2026-12-31 |
| USGS earthquake catalogue | keyless | 1/s | US Government work (public domain). Credit the USGS. Multimedia may carry publicity rights; event data only here. | <https://www.usgs.gov/information-policies-and-instructions/copyrights-and-credits> | 2026-12-31 |
| US Bureau of Labor Statistics | keyless | 1/s | US Government work. Version 2 needs a free registration key (BLS_REGISTRATION_KEY optional; without it, version 1 with lower limits). No attribution wording in the FAQ: cite BLS. | <https://www.bls.gov/developers/api_faqs.htm> | 2026-12-31 |
| US Census Bureau (ACS 5-year) | key | 5/s | Census Data API usage agreement. Products must state: 'This product uses the Census Bureau Data API but is not endorsed or certified by the Census Bureau.' Key is sent as a query parameter; errors never show it. | <https://www.census.gov/data/developers/about/terms-of-service.html> | 2026-12-31 |
| NOAA NCEI Climate Data Online (GHCND) | key | 5/s | Token required (header). 5 requests per second and 10,000 per day per token. Licence NOT VERIFIED: NOAA open-data policy page returned 403 when checked. Cite NCEI. Owner to confirm before public use. | <https://www.ncei.noaa.gov/cdo-web/webservices> | 2026-12-31 |
| ERIC (Education Resources Information Center) | keyless | 1/s | No licence stated; full-text works are copyrighted by authors or publishers. Bibliographic records only are stored. No API key or rate limit stated; this project calls at 1 per second. | <https://eric.ed.gov/?copyright> | 2026-12-31 |
| Urban Institute Education Data Portal (IPEDS directory) | keyless | 1/s | ODC-By 1.0. Cite both the portal and the dataset. No key or rate limit stated; commercial use not addressed. | <https://educationdata.urban.org/documentation/> | 2026-12-31 |
| OpenStax (open textbooks) | keyless | 1/s | Licence differs by book: CC BY 4.0 or CC BY-NC-SA 4.0 (no commercial use). Records cite the book page only, never book text. CMS page API is undocumented: use UNVERIFIED and may change. | <https://openstax.org/terms-of-use> | 2026-12-31 |
| football-data.org (football results) | key | 1/s | Token in X-Auth-Token. Free plan 10 requests per minute. 2018 terms ask users to credit the provider. Licence and commercial use NOT VERIFIED (registration terms page returned 404). Owner to confirm. | <https://docs.football-data.org/general/v4/policies.html> | 2026-12-31 |
| MLB Stats API (MLB results) | keyless | 1/s | MLBAM copyright page: individual, non-commercial, non-bulk use only; commercial use needs written authorisation. The statsapi API's own terms NOT VERIFIED. Owner to confirm. | <https://gdx.mlb.com/components/copyright.txt> | 2026-12-31 |
| BALLDONTLIE (NBA results) | key | 1/s | Key in Authorization header. Free plan 5 requests per minute, basic endpoints for one sport. Terms of service NOT FOUND; licence UNVERIFIED. Owner to confirm. | <https://docs.balldontlie.io/> | 2026-12-31 |
| EPO Open Patent Services (bibliographic search) | key | 1/s | Consumer key and secret (EPO_CONSUMER_KEY and EPO_CONSUMER_SECRET) exchanged for a bearer token. Free up to 4 GB per week; fair-use charter about 10 searches per minute per IP. OPS terms NOT FULLY VERIFIED. Owner to confirm. | <https://www.epo.org/service-support/ordering/ops-terms-and-conditions.html> | 2026-12-31 |
| PatentsView (USPTO patents) | key | 1/s | CC BY 4.0; attribute PatentsView. Header X-Api-Key, 45 requests per minute per key. Key issuance may be suspended: check before relying on it. | <https://patentsview.org/about/terms-privacy> | 2026-12-31 |
| Hugging Face datasets (cards and sample rows) | keyless | 1/s | Per dataset: the licence tag on each card is shown in the record. Platform terms NOT VERIFIED. Owner to confirm. | <https://huggingface.co/terms-of-service> | 2026-12-31 |
| Zenodo research records | keyless | 1/s | Zenodo policy: metadata freely reusable under CC0 unless specified otherwise; each record's own licence applies. API limits NOT VERIFIED. Owner to confirm. | <https://about.zenodo.org/policies/> | 2026-12-31 |
| Kaggle datasets (listings) | key | 1/s | Per dataset licence name is shown in the record. Kaggle terms NOT VERIFIED; endpoint not live-tested. Owner to confirm. | <https://www.kaggle.com/terms> | 2026-12-31 |
| GDELT DOC API (news articles, 7 days) | keyless | 0.2/s | GDELT Project: free use and redistribution with citation and a link to gdeltproject.org (about page). DOC API terms NOT VERIFIED. Owner to confirm. | <https://www.gdeltproject.org/about.html> | 2026-12-31 |
| Wikipedia (English article search) | keyless | 1/s | Article text CC BY-SA 4.0 with attribution. Wikimedia terms of use NOT VERIFIED. Owner to confirm. | <https://foundation.wikimedia.org/wiki/Policy:Terms_of_Use> | 2026-12-31 |
| Wikidata (entity search) | keyless | 1/s | Data CC0 1.0 (Wikidata). Not verified on the page here. Owner to confirm. | <https://www.wikidata.org/wiki/Wikidata:Licensing> | 2026-12-31 |
| Stack Exchange API (Stack Overflow questions) | keyless | 1/s | Content CC BY-SA with attribution; 2024 dump-licence change and API terms NOT VERIFIED (pages unreadable). Owner to confirm. | <https://stackoverflow.com/legal/api-terms-of-use> | 2026-12-31 |
| Nominatim geocoding (OpenStreetMap) | identifier | 1/s | OSM data © OpenStreetMap contributors, ODbL. Usage policy: 1 request per second, cache results, identifying User-Agent. Licence to be verified. Owner to confirm. | <https://operations.osmfoundation.org/policies/nominatim/> | 2026-12-31 |

## No redistribution

This repository contains code, configuration, documentation and result tables. It contains no model weights and no dataset content. The demo replay stores recorded investigations, which contain short quotations and not whole documents.
