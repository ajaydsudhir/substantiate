import json
from pathlib import Path

from substantiate.evaluation.qasper import QasperAdapter

PAPER = {
    "paper-a": {
        "title": "A paper",
        "full_text": [
            {"section_name": "Intro", "paragraphs": ["p1", "p2"]},
            {"section_name": "Results", "paragraphs": ["p3"]},
        ],
        "qas": [
            {
                "question_id": "q1",
                "question": "What is the score?",
                "answers": [
                    {
                        "annotation_id": "a1",
                        "answer": {
                            "unanswerable": True,
                            "extractive_spans": [],
                            "free_form_answer": "",
                            "yes_no": None,
                            "evidence": [],
                        },
                    },
                    {
                        "annotation_id": "a2",
                        "answer": {
                            "unanswerable": False,
                            "extractive_spans": ["91.2"],
                            "free_form_answer": "",
                            "yes_no": None,
                            "evidence": ["p3", "FLOAT SELECTED: Table 1"],
                        },
                    },
                ],
            },
            {
                "question_id": "q2",
                "question": "Is it new?",
                "answers": [
                    {
                        "annotation_id": "a3",
                        "answer": {
                            "unanswerable": True,
                            "extractive_spans": [],
                            "free_form_answer": "",
                            "yes_no": None,
                            "evidence": [],
                        },
                    }
                ],
            },
        ],
    }
}


def write_split(root: Path) -> None:
    (root / "qasper-dev-v0.3.json").write_text(json.dumps(PAPER))


def test_gold_answer_and_evidence_come_from_first_answerable_annotator(
    tmp_path: Path,
) -> None:
    write_split(tmp_path)

    first, _ = list(QasperAdapter(tmp_path).load("dev"))

    assert first.gold_answer == "91.2"
    assert [e.text for e in first.gold_evidence] == ["p3"]  # float reference dropped
    assert first.metadata == {"paper_id": "paper-a", "answerable": "true"}


def test_question_no_annotator_could_answer_is_kept_without_gold(
    tmp_path: Path,
) -> None:
    write_split(tmp_path)

    _, unanswerable = list(QasperAdapter(tmp_path).load("dev"))

    assert unanswerable.gold_answer is None
    assert unanswerable.gold_evidence == ()
    assert unanswerable.metadata["answerable"] == "false"


def test_paper_corpus_is_paragraphs_in_reading_order(tmp_path: Path) -> None:
    write_split(tmp_path)
    assert QasperAdapter(tmp_path).papers("dev") == {"paper-a": ["p1", "p2", "p3"]}


def test_unknown_split_is_refused(tmp_path: Path) -> None:
    import pytest

    with pytest.raises(ValueError, match="unknown split"):
        list(QasperAdapter(tmp_path).load("validation"))
