import json
from pathlib import Path

import pytest

from substantiate.domain.enums import RelationshipType
from substantiate.evaluation import sciclaimeval


def write_release(root: Path) -> None:
    (root / "tables").mkdir(parents=True, exist_ok=True)
    (root / "tables" / "t1.html").write_text("<table><td>91.2</td></table>")
    task1 = [
        {
            "claim_id": "c1",
            "claim": "Accuracy is 91.2.",
            "label": "Supported",
            "evi_type": "table",
            "evi_path": "tables_png/t1.png",
            "evi_path_original": "tables/t1.html",
            "license_name": "CC BY 4.0",
        },
        {
            "claim_id": "c2",
            "claim": "Accuracy is 50.",
            "label": "Refuted",
            "evi_type": "figure",
            "evi_path": "figures/f1.png",
            "license_name": "CC BY-NC-SA 4.0",
        },
    ]
    task2 = [
        {
            "sample_id": "s1",
            "claim": "Accuracy is 91.2.",
            "evidence_id_1": "tables_png/t1.png",
            "evidence_id_2": "tables_png/t2.png",
            "label": "evidence_id_1",
        }
    ]
    (root / sciclaimeval.TASK1_FILE).write_text(json.dumps(task1))
    (root / sciclaimeval.TASK2_FILE).write_text(json.dumps(task2))


def test_task1_pairs_carry_mapping_licence_and_table_text(tmp_path: Path) -> None:
    write_release(tmp_path)

    supported, refuted = list(sciclaimeval.pairs(tmp_path))

    assert supported.gold is RelationshipType.SUPPORTS
    assert supported.lossy is False
    assert supported.evidence_kind == "table"
    assert supported.evidence_text == "<table><td>91.2</td></table>"
    assert refuted.gold is RelationshipType.CONTRADICTS
    assert refuted.lossy is True
    assert refuted.evidence_text is None  # figures are image-only


def test_non_commercial_samples_are_not_demo_safe() -> None:
    assert sciclaimeval.is_demo_safe("CC BY 4.0")
    assert not sciclaimeval.is_demo_safe("CC BY-NC-SA 4.0")
    assert sciclaimeval.is_demo_safe(None) is True


def test_task2_keeps_the_answer_out_of_the_relationship_types(tmp_path: Path) -> None:
    write_release(tmp_path)

    (choice,) = list(sciclaimeval.evidence_choices(tmp_path))

    assert choice.answer == "evidence_id_1"
    assert choice.evidence_1 == "tables_png/t1.png"


def test_non_array_release_is_refused(tmp_path: Path) -> None:
    (tmp_path / sciclaimeval.TASK1_FILE).write_text(json.dumps({"a": 1}))
    with pytest.raises(ValueError, match="JSON array"):
        list(sciclaimeval.pairs(tmp_path))
