import json
from pathlib import Path

import pytest

from substantiate.evaluation.pat_questions import PatQuestionsAdapter


def item(uniq_id: int, answers: list[str], *, multi: bool = False) -> dict[str, object]:
    base: dict[str, object] = {
        "question": f"Who is the head of the government of place {uniq_id}?",
        "subject": {"subject": "Q1", "subLabel": "Place"},
        "text answers": answers,
        "answer annotations": [
            {"ID": f"Q{uniq_id}{n}", "Label": a} for n, a in enumerate(answers)
        ],
        "relations": ["P6", "P108"] if multi else ["P6"],
        "template": "Who is the head of the government of {subject}?",
        "uniq_id": uniq_id,
    }
    if multi:
        base["intermediate entities"] = [{"ID": "Q9", "Label": "Hop"}]
    return base


def write_snapshot(root: Path, snapshot: str) -> None:
    folder = root / snapshot
    folder.mkdir(parents=True)
    single = {"Who is head one?": item(1, ["Ada"])}
    multi = {
        "Who is head two?": item(2, ["Bo", "Cy"], multi=True),
    }
    (folder / "PAT-singlehop.json").write_text(json.dumps(single), encoding="utf-8")
    (folder / "PAT-multihop.json").write_text(json.dumps(multi), encoding="utf-8")


def test_snapshot_date_anchors_every_answer(tmp_path: Path) -> None:
    write_snapshot(tmp_path, "Dec2023")

    (question,) = PatQuestionsAdapter(tmp_path, snapshot="Dec2023").load("single")

    assert question.answer_date == "2023-12-30"
    assert question.id == "Dec2023-1"
    assert question.gold_answer == "Ada"


def test_set_valued_answers_are_joined_and_counted(tmp_path: Path) -> None:
    write_snapshot(tmp_path, "Dec2021")

    (question,) = PatQuestionsAdapter(tmp_path, snapshot="Dec2021").load("multi")

    assert question.gold_answer == "Bo; Cy"
    assert question.metadata["answer_count"] == "2"
    assert question.metadata["hops"] == "multi"
    assert question.metadata["relations"] == "P6 P108"


def test_single_hop_is_marked_single(tmp_path: Path) -> None:
    write_snapshot(tmp_path, "Dec2023")

    (question,) = PatQuestionsAdapter(tmp_path, snapshot="Dec2023").load("single")

    assert question.metadata["hops"] == "single"


def test_snapshot_without_checked_date_is_refused(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="no checked date"):
        PatQuestionsAdapter(tmp_path, snapshot="March2024")


def test_question_without_answer_is_refused(tmp_path: Path) -> None:
    folder = tmp_path / "Dec2023"
    folder.mkdir()
    bad = {"Who?": item(7, [""])}
    (folder / "PAT-singlehop.json").write_text(json.dumps(bad), encoding="utf-8")

    with pytest.raises(ValueError, match="no answer"):
        list(PatQuestionsAdapter(tmp_path, snapshot="Dec2023").load("single"))


def test_unknown_split_is_refused(tmp_path: Path) -> None:
    write_snapshot(tmp_path, "Dec2023")

    with pytest.raises(ValueError, match="unknown split"):
        list(PatQuestionsAdapter(tmp_path, snapshot="Dec2023").load("dev"))
