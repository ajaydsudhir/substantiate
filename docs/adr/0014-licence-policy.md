# Licence policy for shipped dependencies

## Context and Problem Statement

The project is MIT-licensed and plans a public demo. The shipped image installs 241 packages: the `app` and `ml` dependency groups, without the CUDA wheels that the CPU image leaves out. Some of those packages carry copyleft licences, and a few report no licence in their metadata. The policy needs to say which licences the image may ship, and how the check that enforces it works. It applies to every package in the image, not to the models and datasets, which are covered in [THIRD_PARTY.md](../../THIRD_PARTY.md).

## Considered Options

* Allow strong copyleft (GPL, AGPL) when it is accepted case by case in an ADR
* Forbid strong copyleft, allow weak copyleft (LGPL, MPL) with notices, and review every unknown licence by hand
* Forbid every copyleft licence, and replace `psycopg` and the MPL packages

## Decision Outcome

Chosen option: "Forbid strong copyleft, allow weak copyleft with notices, and review every unknown licence by hand", because it blocks the licences that would change the terms of a public demo, and it keeps the packages the project needs.

The rules, enforced by `scripts/check_licences.py` in CI and by `just supply-chain`:

* A GPL or AGPL licence on any shipped package fails the check. An exception needs an entry in `ACCEPTED` in the script and an ADR that gives the reason.
* A missing or `UNKNOWN` licence fails the check until the package is in `REVIEWED`. The entry records the licence found in the package's own source distribution, because the metadata was empty.
* Weak copyleft passes. Its notices go into `THIRD_PARTY.md`.
* The check reads the first line of a licence field only. Some packages paste their full licence text into that field.

Accepted at the time of this decision:

* `psycopg` and `psycopg-binary` 3.3.10, LGPL-3.0-only. The project uses them as unmodified libraries and does not link them into its own code, so a user can replace them.
* MPL-2.0 packages (for example `certifi`, `orjson`, `tqdm`, `meteorjson`). The MPL applies per file, so project code is not affected.
* `huey` 3.5.5 (MIT), `skops` 0.16.0 (MIT) and `zss` 1.2.0 (BSD-style). Their metadata reports UNKNOWN; the licence files are in the source distributions.

Noted for follow-up, not changed here:

* `marker-pdf` is in the `ml` group and so in the image, but the runtime path uses Docling (ADR 0006). Its code is Apache-2.0. Its model weights are under OpenRAIL-M, which ADR 0006 already excludes from the demo. Moving it to a spike environment would take it out of the image.
* PyMuPDF (AGPL-3.0) and MinerU (AGPL-3.0 weights) are not in the image. If either is ever added, this policy blocks it.

### Consequences

* Good, because a GPL or AGPL package cannot reach the public image without a visible decision in an ADR.
* Good, because every UNKNOWN licence is reviewed against its own source, not assumed.
* Bad, because LGPL and MPL terms still need notices and attention in each release.
* Bad, because the check reads metadata. A package that declares a permissive licence in metadata but ships copyleft code would pass. The check is a gate, not a legal review.
* Bad, because the check covers the shipped set only. Development tools in the `dev` group are not checked.

### Drop condition

Revisit when a package in the image carries a licence this policy does not name, or when the demo's hosting or publication terms change.
