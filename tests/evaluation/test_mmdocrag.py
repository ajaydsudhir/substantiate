import json
from pathlib import Path

import pytest

from substantiate.evaluation.mmdocrag import items


def record() -> dict[str, object]:
    return {
        "q_id": 0,
        "doc_name": "report",
        "question": "How many percent?",
        "question_type": "Descriptive",
        "text_quotes": [
            {"quote_id": "text1", "type": "text", "text": "A is 46%.", "page_id": 1},
            {"quote_id": "text2", "type": "text", "text": "B is 27%.", "page_id": 2},
        ],
        "img_quotes": [
            {
                "quote_id": "image1",
                "type": "image",
                "img_description": "bar chart",
                "page_id": 3,
                "img_path": "images/x.jpg",
            },
        ],
        "gold_quotes": ["image1", "text2"],
        "answer_short": ["46", "27"],
    }


def write(path: Path, *records: dict[str, object]) -> Path:
    path.write_text("\n".join(json.dumps(r) for r in records) + "\n", encoding="utf-8")
    return path


def test_gold_quotes_are_resolved_and_candidates_include_hard_negatives(
    tmp_path: Path,
) -> None:
    (item,) = list(items(write(tmp_path / "e.jsonl", record())))

    assert item.question.gold_answer == "46, 27"
    assert [e.locator for e in item.question.gold_evidence] == ["image1", "text2"]
    assert item.question.gold_evidence[0].text == "bar chart"
    assert [c.locator for c in item.candidates] == ["text1", "text2", "image1"]
    hard_negatives = [
        c.locator for c in item.candidates if c.locator not in {"image1", "text2"}
    ]
    assert hard_negatives == ["text1"]


def test_gold_id_missing_from_candidates_fails_loudly(tmp_path: Path) -> None:
    bad = record()
    bad["gold_quotes"] = ["text9"]

    with pytest.raises(ValueError, match="not among candidates"):
        list(items(write(tmp_path / "e.jsonl", bad)))
