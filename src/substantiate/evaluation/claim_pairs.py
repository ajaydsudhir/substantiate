"""Labelled claim-evidence pairs for verifier calibration (plan commits 126 to 130).

Each source label maps to one relationship type, following ADR 0007. A mapping
is flagged `lossy` when the source cannot express the type's meaning: a
perturbed statement is a single edited claim, so it is not a `partially
supports` case. Results are reported per dataset and never pooled across
datasets with different label definitions.
"""

from dataclasses import dataclass
from typing import Final

from substantiate.domain.enums import RelationshipType


@dataclass(frozen=True)
class LabelMapping:
    relationship: RelationshipType
    lossy: bool


# (dataset, source label) -> relationship type. Keys are exact source strings.
MAPPINGS: Final[dict[tuple[str, str], LabelMapping]] = {
    ("sciver", "True"): LabelMapping(RelationshipType.SUPPORTS, lossy=False),
    ("sciver", "False"): LabelMapping(RelationshipType.CONTRADICTS, lossy=True),
    ("sciclaimeval", "Supported"): LabelMapping(RelationshipType.SUPPORTS, lossy=False),
    ("sciclaimeval", "Refuted"): LabelMapping(RelationshipType.CONTRADICTS, lossy=True),
    ("scifact", "SUPPORT"): LabelMapping(RelationshipType.SUPPORTS, lossy=False),
    ("scifact", "CONTRADICT"): LabelMapping(RelationshipType.CONTRADICTS, lossy=False),
    # Each contradicting claim is an edited copy of a supporting one, as in SciVer.
    ("musciclaims", "SUPPORT"): LabelMapping(RelationshipType.SUPPORTS, lossy=False),
    ("musciclaims", "CONTRADICT"): LabelMapping(
        RelationshipType.CONTRADICTS, lossy=True
    ),
}


def map_label(dataset: str, source_label: str) -> LabelMapping:
    """The relationship for one source label. An unknown label is an error."""
    try:
        return MAPPINGS[(dataset, source_label)]
    except KeyError:
        raise ValueError(
            f"no mapping for label {source_label!r} in dataset {dataset!r}"
        ) from None


@dataclass(frozen=True)
class LabelledPair:
    dataset: str
    pair_id: str
    claim: str
    gold: RelationshipType
    source_label: str
    lossy: bool
    evidence_kind: str  # "text", "table" or "figure"
    evidence_ref: str  # path or identifier of the evidence in the source
    evidence_text: str | None = None  # None when the evidence is image-only
    license_name: str | None = None
