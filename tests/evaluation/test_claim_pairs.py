import pytest

from substantiate.domain.enums import RelationshipType
from substantiate.evaluation.claim_pairs import map_label


@pytest.mark.parametrize(
    ("dataset", "label", "relationship", "lossy"),
    [
        ("sciver", "True", RelationshipType.SUPPORTS, False),
        ("sciver", "False", RelationshipType.CONTRADICTS, True),
        ("sciclaimeval", "Supported", RelationshipType.SUPPORTS, False),
        ("sciclaimeval", "Refuted", RelationshipType.CONTRADICTS, True),
        ("scifact", "SUPPORT", RelationshipType.SUPPORTS, False),
        ("scifact", "CONTRADICT", RelationshipType.CONTRADICTS, False),
        ("musciclaims", "SUPPORT", RelationshipType.SUPPORTS, False),
        ("musciclaims", "CONTRADICT", RelationshipType.CONTRADICTS, True),
    ],
)
def test_source_labels_map_as_adr_0007_records(
    dataset: str, label: str, relationship: RelationshipType, lossy: bool
) -> None:
    mapping = map_label(dataset, label)
    assert mapping.relationship is relationship
    assert mapping.lossy is lossy


def test_unknown_label_is_an_error_not_a_guess() -> None:
    with pytest.raises(ValueError, match="no mapping"):
        map_label("scifact", "NOT_ENOUGH_INFO")
