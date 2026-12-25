import json
from pathlib import Path

import pytest

from substantiate.evaluation.mmdocrag import items, quote_selection_f1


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


def _fake_ocr(image: Path) -> str:
    return f"ocr:{image.name}"


def _fake_vlm(image: Path) -> str:
    return f"vlm:{image.name}"


def test_each_quote_gets_text_ocr_and_vlm_renderings(tmp_path: Path) -> None:
    (item,) = list(
        items(
            write(tmp_path / "e.jsonl", record()),
            image_dir=tmp_path,
            ocr=_fake_ocr,
            vlm=_fake_vlm,
        )
    )

    text = item.renderings["text1"]
    assert (text.text, text.ocr, text.vlm) == ("A is 46%.", None, None)
    image = item.renderings["image1"]
    # The dataset's description is the text rendering of an image quote.
    assert (image.text, image.ocr, image.vlm) == (
        "bar chart",
        "ocr:x.jpg",
        "vlm:x.jpg",
    )


def test_renderings_not_run_are_recorded_as_none(tmp_path: Path) -> None:
    (item,) = list(items(write(tmp_path / "e.jsonl", record())))

    image = item.renderings["image1"]
    assert (image.text, image.ocr, image.vlm) == ("bar chart", None, None)


def test_image_renderers_need_the_image_directory(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="image_dir"):
        list(items(write(tmp_path / "e.jsonl", record()), ocr=_fake_ocr))


def test_quote_selection_f1_on_fixture_selections(tmp_path: Path) -> None:
    # The fixture gold is {image1, text2}; text1 is a hard negative.
    (item,) = list(items(write(tmp_path / "e.jsonl", record())))
    gold = {str(e.locator) for e in item.question.gold_evidence}
    assert gold == {"image1", "text2"}

    assert quote_selection_f1({"image1", "text2"}, gold) == 1.0
    assert quote_selection_f1({"image1", "text2", "text1"}, gold) == pytest.approx(0.8)
    assert quote_selection_f1({"image1", "text1"}, gold) == pytest.approx(0.5)
    assert quote_selection_f1({"text1"}, gold) == 0.0
    assert quote_selection_f1(set(), gold) == 0.0


def test_quote_selection_f1_with_no_gold_follows_the_citation_convention() -> None:
    assert quote_selection_f1(set(), set()) == 1.0
    assert quote_selection_f1({"text1"}, set()) == 0.0
