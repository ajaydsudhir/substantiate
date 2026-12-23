import json
from pathlib import Path

import pytest

from substantiate.domain.enums import RelationshipType
from substantiate.evaluation import sciver


def record(**fields: object) -> dict[str, object]:
    base = {
        "claim": "Model A beats B.",
        "claim_type": "direct",
        "label": True,
        "origin_statement": "Model A beats B.",
        "perturbed_statement": "Model A loses to B.",
        "image_path": "./SciVer/images/p_table1.png",
        "type": "table",
        "item": "1",
        "paper_path": "./SciVer/papers/p.json",
    }
    base.update(fields)
    return base


def write(root: Path, name: str, records: list[dict[str, object]]) -> None:
    (root / name).write_text(json.dumps(records))
    papers = root / "papers"
    papers.mkdir(exist_ok=True)
    # Paper file with one table, so table items resolve to text.
    (papers / "p.json").write_text(
        json.dumps({"tables": {"1": {"table_html": "<table><td>1</td></table>"}}})
    )


def test_true_label_is_supports_and_false_is_lossy_contradicts(tmp_path: Path) -> None:
    write(
        tmp_path,
        sciver.SPLIT_FILES["valset"],
        [
            record(),
            record(
                claim="Model A loses to B.",
                label=False,
            ),
        ],
    )

    supported, contradicted = list(sciver.pairs(tmp_path, split="valset"))

    assert supported.gold is RelationshipType.SUPPORTS
    assert supported.lossy is False
    assert contradicted.gold is RelationshipType.CONTRADICTS
    assert contradicted.lossy is True
    assert supported.evidence_kind == "table"
    assert supported.evidence_ref == "./SciVer/images/p_table1.png"


def test_sequential_claim_keeps_both_evidence_items(tmp_path: Path) -> None:
    sequential: dict[str, object] = {
        "claim": "Model A beats B on both tasks.",
        "claim_type": "sequential",
        "label": True,
        "origin_statement": "Model A beats B on both tasks.",
        "perturbed_statement": "Model A beats B on one task.",
        "item1": "4",
        "item2": "2",
        "item1_type": "figure",
        "item2_type": "table",
        "item1_path": "./SciVer/images/fig4.png",
        "item2_path": "./SciVer/images/tab2.png",
        "paper_path": "./SciVer/papers/p.json",
    }
    write(tmp_path, sciver.SPLIT_FILES["testset"], [sequential])

    (pair,) = list(sciver.pairs(tmp_path, split="testset"))

    assert pair.evidence_kind == "multi"
    assert pair.evidence_ref == "./SciVer/images/fig4.png | ./SciVer/images/tab2.png"


def test_claim_that_does_not_match_its_label_is_refused(tmp_path: Path) -> None:
    write(tmp_path, sciver.SPLIT_FILES["valset"], [record(label=False)])
    with pytest.raises(ValueError, match="does not match its label"):
        list(sciver.pairs(tmp_path, split="valset"))


def test_unknown_split_is_refused(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="unknown split"):
        list(sciver.pairs(tmp_path, split="train"))


def test_parallel_claim_also_keeps_both_items(tmp_path: Path) -> None:
    parallel: dict[str, object] = {
        "claim": "One model gains on the table.",
        "claim_type": "parallel",
        "label": False,
        "origin_statement": "Both models gain on the table.",
        "perturbed_statement": "One model gains on the table.",
        "item1": "1",
        "item2": "1",
        "item1_type": "table",
        "item2_type": "table",
        "item1_path": "./SciVer/images/t1.png",
        "item2_path": "./SciVer/images/t2.png",
        "paper_path": "./SciVer/papers/p.json",
    }
    write(tmp_path, sciver.SPLIT_FILES["valset"], [parallel])

    (pair,) = list(sciver.pairs(tmp_path, split="valset"))

    assert pair.evidence_ref == "./SciVer/images/t1.png | ./SciVer/images/t2.png"
    assert pair.gold is RelationshipType.CONTRADICTS


def test_table_items_get_their_html_and_chart_items_stay_image_only(
    tmp_path: Path,
) -> None:
    table_claim = record(claim_type="direct", type="table", item="1")
    chart_claim = record(
        claim="Model A beats B on the chart.",
        origin_statement="Model A beats B on the chart.",
        claim_type="direct",
        type="chart",
        item="2",
    )
    write(tmp_path, sciver.SPLIT_FILES["valset"], [table_claim, chart_claim])

    table_pair, chart_pair = list(sciver.pairs(tmp_path, split="valset"))

    assert table_pair.evidence_text == "<table><td>1</td></table>"
    assert chart_pair.evidence_text is None
