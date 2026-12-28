"""DeepFact-Bench loader (step 269): items, labels, out-of-domain label, refusals."""

import json
from pathlib import Path

import pytest

from substantiate.evaluation.deepfact import OUT_OF_DOMAIN, DeepFactAdapter


def _row(**changes: object) -> dict[str, object]:
    row: dict[str, object] = {
        "report_id": "health_Rea-Wor",
        "sentence_idx": 2,
        "sentence": "The report compares two treatment regimens.",
        "domain": "health",
        "sampled": "sampled",
        "human_verdict": "supported",
        "agent_verdict": "inconclusive",
    }
    row.update(changes)
    return row


def _write(tmp_path: Path, rows: list[dict[str, object]]) -> Path:
    path = tmp_path / "test.json"
    path.write_text(json.dumps(rows), encoding="utf-8")
    return path


def test_each_row_becomes_a_claim_with_its_human_verdict(tmp_path: Path) -> None:
    path = _write(
        tmp_path, [_row(), _row(sentence_idx=3, human_verdict="contradictory")]
    )

    items = list(DeepFactAdapter(path).load("test"))

    assert [i.id for i in items] == ["health_Rea-Wor:2", "health_Rea-Wor:3"]
    assert items[0].text == "The report compares two treatment regimens."
    assert items[0].gold_answer == "supported"
    assert items[1].gold_answer == "contradictory"
    assert items[0].gold_evidence == ()
    assert items[0].dataset == "deepfact"


def test_every_item_is_labelled_out_of_domain(tmp_path: Path) -> None:
    items = list(DeepFactAdapter(_write(tmp_path, [_row()])).load("test"))

    assert items[0].metadata["domain"] == OUT_OF_DOMAIN
    assert items[0].metadata["report_domain"] == "health"


def test_the_agent_verdict_is_not_the_gold_label(tmp_path: Path) -> None:
    items = list(DeepFactAdapter(_write(tmp_path, [_row()])).load("test"))

    assert items[0].gold_answer == "supported"
    assert "agent_verdict" not in items[0].metadata


def test_a_missing_or_unknown_verdict_is_refused(tmp_path: Path) -> None:
    path = _write(tmp_path, [_row(human_verdict=None)])

    with pytest.raises(ValueError, match="verdict None"):
        list(DeepFactAdapter(path).load("test"))


def test_a_duplicate_item_is_refused(tmp_path: Path) -> None:
    path = _write(tmp_path, [_row(), _row()])

    with pytest.raises(ValueError, match="duplicate"):
        list(DeepFactAdapter(path).load("test"))


def test_only_the_test_split_exists(tmp_path: Path) -> None:
    adapter = DeepFactAdapter(_write(tmp_path, [_row()]))

    with pytest.raises(ValueError, match="only 'test'"):
        list(adapter.load("validation"))


def test_a_missing_file_is_refused(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        list(DeepFactAdapter(tmp_path / "absent.json").load("test"))
