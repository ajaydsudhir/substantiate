from dataclasses import FrozenInstanceError

import pytest

from substantiate.evaluation.dataset import GoldEvidence, Question


def test_question_holds_gold_evidence_and_answer() -> None:
    question = Question(
        id="q1",
        dataset="fixture",
        text="How much memory?",
        gold_evidence=(GoldEvidence(source_id="doc-1", locator="page 3"),),
        gold_answer="6 GB",
    )

    assert question.gold_evidence[0].source_id == "doc-1"
    with pytest.raises(FrozenInstanceError):
        setattr(question, "text", "changed")  # noqa: B010 (checks frozen dataclass)


def test_empty_source_id_is_rejected() -> None:
    with pytest.raises(ValueError, match="source_id"):
        GoldEvidence(source_id="")


def test_bbox_with_reversed_corners_is_rejected() -> None:
    with pytest.raises(ValueError, match="bbox"):
        GoldEvidence(source_id="d", bbox=(5.0, 0.0, 1.0, 2.0))


def test_empty_question_id_is_rejected() -> None:
    with pytest.raises(ValueError, match="id"):
        Question(id="", dataset="d", text="q")


def test_blank_question_text_is_rejected() -> None:
    with pytest.raises(ValueError, match="no text"):
        Question(id="q", dataset="d", text="   ")
