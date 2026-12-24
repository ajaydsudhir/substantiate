import csv
from pathlib import Path

import pytest

from substantiate.evaluation.wikicontradict import WikiContradictAdapter

COLUMNS = [
    "question_ID",
    "question",
    "context1",
    "context2",
    "answer1",
    "answer2",
    "contradictType",
    "samepassage",
    "merged_context",
    "ref_answer",
    "WikipediaArticleTitle",
    "url",
]
URL = "https://en.wikipedia.org/wiki/Example"


def row(**overrides: str) -> dict[str, str]:
    base = {
        "question_ID": "1",
        "question": "Which compound is present?",
        "context1": "Apomorphine is present.",
        "context2": "Aporphine is present.",
        "answer1": "Apomorphine",
        "answer2": "Aporphine",
        "contradictType": "Implicit (reasoning required)",
        "samepassage": "Different",
        "merged_context": "",
        "ref_answer": "Apomorphine|Aporphine",
        "WikipediaArticleTitle": "Example",
        "url": URL,
    }
    base.update(overrides)
    return base


def write_csv(root: Path, rows: list[dict[str, str]]) -> None:
    with (root / "WikiContradict_dataset_v1_rag_qa.csv").open(
        "w", encoding="utf-8", newline=""
    ) as handle:
        writer = csv.DictWriter(handle, fieldnames=COLUMNS)
        writer.writeheader()
        writer.writerows(rows)


def test_question_keeps_both_conflicting_passages_as_gold(tmp_path: Path) -> None:
    write_csv(tmp_path, [row()])

    (question,) = WikiContradictAdapter(tmp_path).load("full")

    assert question.id == "1"
    assert question.dataset == "wikicontradict"
    assert question.text == "Which compound is present?"
    assert [e.locator for e in question.gold_evidence] == ["context1", "context2"]
    assert [e.text for e in question.gold_evidence] == [
        "Apomorphine is present.",
        "Aporphine is present.",
    ]
    assert {e.source_id for e in question.gold_evidence} == {URL}


def test_gold_answer_joins_both_answers_with_semicolon(tmp_path: Path) -> None:
    write_csv(tmp_path, [row(ref_answer="No.|Yes.")])

    (question,) = WikiContradictAdapter(tmp_path).load("full")

    assert question.gold_answer == "No.; Yes."


def test_label_mapping_is_kept_in_metadata(tmp_path: Path) -> None:
    write_csv(
        tmp_path,
        [
            row(contradictType="Explicit", samepassage="Same"),
            row(question_ID="2", contradictType="Implicit (reasoning required)"),
        ],
    )

    explicit, implicit = WikiContradictAdapter(tmp_path).load("full")

    assert explicit.metadata["conflict"] == "explicit"
    assert explicit.metadata["same_passage"] == "true"
    assert implicit.metadata["conflict"] == "implicit"
    assert implicit.metadata["same_passage"] == "false"


def test_unknown_contradict_type_is_refused(tmp_path: Path) -> None:
    write_csv(tmp_path, [row(contradictType="Maybe")])

    with pytest.raises(ValueError, match="unknown contradictType"):
        list(WikiContradictAdapter(tmp_path).load("full"))


def test_empty_passage_is_refused(tmp_path: Path) -> None:
    write_csv(tmp_path, [row(context2="  ")])

    with pytest.raises(ValueError, match="empty context2"):
        list(WikiContradictAdapter(tmp_path).load("full"))


def test_only_the_full_split_exists(tmp_path: Path) -> None:
    write_csv(tmp_path, [row()])

    with pytest.raises(ValueError, match="only 'full'"):
        list(WikiContradictAdapter(tmp_path).load("test"))
