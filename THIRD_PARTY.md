# Third-party software, models and datasets

This file lists what Substantiate depends on and the terms that apply to it. It is a notice, not legal advice. Each entry links to the place where the decision was recorded.

Substantiate's own code is under the MIT licence (see [LICENSE](LICENSE)).

## Software dependencies

The image ships 241 packages: the `app` and `ml` dependency groups, without the CUDA wheels that the CPU image leaves out. The policy and the check are in [ADR 0014](docs/adr/0014-licence-policy.md) and `scripts/check_licences.py`. The check runs in CI and as `just supply-chain`.

Most shipped packages are under MIT, BSD or Apache-2.0 licences. Three licence families need a note:

| Package | Licence | Note |
|---|---|---|
| `psycopg`, `psycopg-binary` 3.3.10 | LGPL-3.0-only | Used unmodified as a library. Accepted in ADR 0014 |
| `certifi`, `orjson`, `tqdm`, `meteorjson` and others | MPL-2.0 (weak copyleft, per file) | No change to their files. `orjson` also offers Apache-2.0 or MIT |
| `huey`, `skops`, `zss` | MIT, MIT, BSD-style | Metadata reports UNKNOWN. Checked against the licence file in each source distribution |

No package in the shipped set is under GPL or AGPL. The check fails if one is added.

Known vulnerabilities in three shipped packages have no fixed release that the lock can take. They are listed with their reasons in the CI workflow and in [docs/threat-model.md](docs/threat-model.md).

The packages the development tools need (for example `pytest`, `ruff`, `ty`, `import-linter`) are not shipped and are not in this table.

## Models

Models are downloaded at run time or from their own hosts. Their weights are not stored in this repository.

| Model | Used for | Licence | Source |
|---|---|---|---|
| Qwen3-Embedding-0.6B | Dense retrieval embeddings | Apache-2.0 | [ADR 0005](docs/adr/0005-retrieval-stack.md) |
| bge-reranker-v2-m3 | Cross-encoder reranking | Apache-2.0 | [ADR 0005](docs/adr/0005-retrieval-stack.md) |
| bge-m3, multilingual-e5-large-instruct | Embedding comparison only (spike) | MIT | [ADR 0005](docs/adr/0005-retrieval-stack.md) |
| Docling models | PDF layout and table parsing | CDLA-Permissive-2.0 and Apache-2.0 | [ADR 0006](docs/adr/0006-pdf-parser.md) |
| Marker model weights | Spike comparison only; not used at run time | Modified OpenRAIL-M | [ADR 0006](docs/adr/0006-pdf-parser.md) |
| MinerU model weights | Not used | AGPL-3.0 | [ADR 0006](docs/adr/0006-pdf-parser.md) excludes it |
| Hosted models (Anthropic, OpenAI, Google Gemini) | Generation, verification, vision | Each provider's terms | [ADR 0003](docs/adr/0003-llm-gateway.md), [ADR 0008](docs/adr/0008-vision-tier.md) |
| Qwen3-VL 8B, hosted on DeepInfra | Vision comparison only (open decision D1) | Not yet checked for this project; the hosted service has its own terms | [ADR 0008](docs/adr/0008-vision-tier.md) |

Hosted model outputs are subject to the provider's terms. The project does not redistribute them as a model.

## Datasets

Datasets are not redistributed in this repository. Download scripts fetch them from their hosts, and each dataset is read from a local copy. Terms recorded in [ADR 0007](docs/adr/0007-datasets-subsets-label-mapping.md) and the adapter docstrings:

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

Search and metadata are read through the public APIs of Tavily, arXiv, OpenAlex, Crossref, Semantic Scholar and GitHub. Their terms of use apply, including rate limits and attribution. Stored responses serve evaluation and replay, and the public replay shows only short quotations, as described above.

## No redistribution

This repository contains code, configuration, documentation and result tables. It contains no model weights and no dataset content. The demo replay stores recorded investigations, which contain short quotations and not whole documents.
