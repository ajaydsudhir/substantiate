# Map binary benchmark labels to supports and contradicts, and report each dataset separately

## Context and Problem Statement

The verifier (phase 7) and the evaluation harness (phase 4) need labelled claim-evidence pairs. Commit 32 recorded the licences and formats of the candidate datasets. This decision fixes which datasets and subsets the MVP uses, how their labels map to the six relationship types in `docs/architecture.md`, and which licence clauses limit use. It covers SciVer and SciClaimEval in detail, because they are the multimodal calibration sets. It does not choose the vision model (ADR 0008) or the parser (ADR 0006).

## Considered Options

* Map binary labels to `supports` and `contradicts`, flag the other four relationship types as not represented, and report each dataset separately
* Also invent labels for `partially supports`, `contextualizes`, `does not address` and `insufficient information` from the source data
* Pool all datasets into one metric

## Decision Outcome

Chosen option: "Map binary labels to `supports` and `contradicts`, flag the other four types as not represented, and report each dataset separately", because the sources give only binary labels. Inventing the other four would produce labels no annotator gave, and would make the confusion matrix (phase 7) measure the mapping rather than the verifier. Pooling would mix the label definitions of different sources.

### Label mapping

| Dataset | Source label | Relationship type | Flag |
|---|---|---|---|
| SciVer | `True` (origin statement) | `supports` | Not lossy |
| SciVer | `False` (perturbed statement) | `contradicts` | Lossy: the perturbed statement is a single edited claim, so a `partially supports` case cannot occur |
| SciClaimEval task 1 | `Supported` | `supports` | Not lossy |
| SciClaimEval task 1 | `Refuted` | `contradicts` | Lossy, same reason as SciVer |
| SciClaimEval task 2 | `evidence_id_1` or `evidence_id_2` | not a relationship label | Pairwise evidence selection. A separate task type with its own metric (accuracy), not mapped to the six types |
| SciFact | `SUPPORT` | `supports` | Not lossy. Rationale sentences are the evidence (phase 7, commit 129) |
| SciFact | `CONTRADICT` | `contradicts` | Not lossy |
| SciFact | no evidence (NOT_ENOUGH_INFO in the paper) | not mapped | Skipped, not labelled `insufficient information`: a claim with no rationale has no evidence to pair with. Test labels are hidden, so only train and dev are used |

(Amended in phase 7: the SciFact rows were added when its adapter was built, commit 129. They are direct labels, so no lossy flag applies.)

(Amended in phase 7, commit 128: MuSciClaims has a loader, `evaluation/musciclaims.py`, because plan row 128 asks for one. Its evidence is the figure image only, so the text verifier cannot score any of its pairs. The calibration report lists it with 0 scored pairs and all pairs counted as image-only. Its labels are SUPPORT (direct) and CONTRADICT (lossy: each contradicting claim is an edited copy of a supporting one). Licence is still not established, so MuSciClaims results must not be reported as a benchmark score.)

The four types with no source label (`partially supports`, `contextualizes`, `does not address`, `insufficient information`) are reported as not measured for these datasets. Their absence is a limitation of the calibration, not a result.

### Datasets and subsets

| Dataset | Role | Size used | Subsets |
|---|---|---|---|
| ViDoRe V3 | Core, retrieval and evidence location | finance_en, corpus 2.94k rows | per-document licence checked before reuse |
| SciVer | Core, multimodal calibration | valset 1,000 and testset 2,000 claims (3,000 total), balanced True/False | `claim_type`: direct, analytical (single item, chart or table), parallel, sequential (two items each, no `type` field) |
| SciClaimEval | Core, table and figure verification | dev task 1: 727 claims; dev task 2: 338 pairs | task 1 by `evi_type` (table or figure) and `domain`; task 2 as a separate task |
| QASPER | Core, domain fit | 5,049 questions | full set |
| WikiContradict | Core, conflicting evidence | under 1K rows | full set |
| UniDoc-Bench | Eval-only, optional | 1.6k questions | see licence clauses |
| MMDocRAG | Eval-only | 4,055 QA pairs | see licence clauses |
| SciFact | Eval-only, verifier calibration | 1,261 / 450 / 300 claims | see licence clauses |
| FreshQA | Eval-only, temporal relevance | not stated | keep a dated snapshot |
| MRMR | Supplementary, not in MVP | 1,435 to 1,502 examples | none |
| MuSciClaims | Loader only; reported as 0 scored pairs (amended, see below) | 1,010 labelled pairs (test split) | licence not established |
| PAT-Questions | Dropped | not used | licence not established |

SciVer's test labels are public in `testset.json`. The benchmark therefore cannot claim a hidden test set. Calibration results must say so.

### Licence clauses

* SciVer and SciClaimEval: CC BY 4.0 at dataset level. SciClaimEval samples have their own licences: 649 of 727 task-1 samples are CC BY 4.0. The rest are CC BY-NC-SA, CC BY-SA, CC BY-NC or public domain. Samples under non-commercial licences are excluded from any public demo and kept for offline evaluation only.
* UniDoc-Bench: CC BY-NC 4.0. The card also restricts use to develop models that compete with OpenAI (generated with GPT-4.1). Eval-only, not shipped. Needs a Hugging Face token.
* OmniDocBench: research use only (step 30 notes). Eval-only.
* MMDocRAG: the HF card says Apache-2.0, the upstream repository says CC BY-NC 4.0 and research use only. Treated as the stricter reading: eval-only.

### OCR path

Text-only sets (QASPER, WikiContradict, SciFact, MMDocRAG quotes) need no OCR. ViDoRe V3 ships OCR markdown. Image-only evidence (SciVer and SciClaimEval figures and tables, UniDoc-Bench pages) goes to the vision tier (ADR 0008), not to an OCR step.

### Consequences

* Good, because each mapping is written down with its loss, so phase 7 metrics can be read against the source labels.
* Good, because only datasets with usable licences feed the public demo. Non-commercial and unclear sources stay offline.
* Bad, because four of six relationship types have no measured ground truth. The verifier cannot be calibrated on `partially supports` or `insufficient information` from these sets.
* Bad, because SciVer's test labels are public, so the numbers can leak into prompt tuning. Keep a split for tuning and report the test set once.
* Bad, because the step 32 table gives 352 dev pairs for SciClaimEval task 2, but the file has 338, and gives 1,664 samples, while the dev task 1 file has 727. Those counts come from the full benchmark or a different split and are not used here. Re-check against the test release before reporting numbers.

### Drop condition

Revisit the mapping if a dataset with graded relationship labels is added, or if a hand check of 50 SciVer or SciClaimEval items finds that `False` often means a partial match. In that case, add a `partially supports` label for those items only and record the change in this ADR.
