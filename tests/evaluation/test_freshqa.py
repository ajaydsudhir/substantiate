import csv
from pathlib import Path

import pytest

from substantiate.evaluation.freshqa import FreshQAAdapter

HEADER = [
    "id",
    "split",
    "question",
    "effective_year",
    "next_review",
    "false_premise",
    "num_hops",
    "fact_type",
    "source",
    *(f"answer_{n}" for n in range(10)),
    "note",
]


def row(**overrides: str) -> dict[str, str]:
    base = {column: "" for column in HEADER}
    base.update(
        {
            "id": "0",
            "split": "TEST",
            "question": "What is the first animal to land on the moon?",
            "effective_year": "before 2022",
            "next_review": "occasionally",
            "false_premise": "TRUE",
            "num_hops": "one-hop",
            "fact_type": "slow-changing",
            "source": "https://en.wikipedia.org/wiki/Example#:~:text=quoted",
            "answer_0": "No animal has landed yet.",
            "answer_1": "Armstrong, one could say.",
        }
    )
    base.update(overrides)
    return base


def write_sheet(root: Path, rows: list[dict[str, str]]) -> None:
    """Same layout as the Google Sheet export: two banner rows, then the header."""
    with (root / "freshqa.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["Warning: banner"])
        writer.writerow([])
        writer.writerow(HEADER)
        for item in rows:
            writer.writerow([item[column] for column in HEADER])


def test_banner_rows_are_skipped_and_split_filters(tmp_path: Path) -> None:
    write_sheet(tmp_path, [row(id="0", split="TEST"), row(id="1", split="DEV")])

    (dev,) = FreshQAAdapter(tmp_path).load("dev")
    assert dev.id == "1"
    (test,) = FreshQAAdapter(tmp_path).load("test")
    assert test.id == "0"


def test_answers_are_alternatives_joined_and_empty_slots_dropped(
    tmp_path: Path,
) -> None:
    write_sheet(tmp_path, [row()])

    (question,) = FreshQAAdapter(tmp_path).load("test")

    assert question.gold_answer == (
        "No animal has landed yet. | Armstrong, one could say."
    )


def test_year_is_kept_as_text_and_no_full_date_is_invented(tmp_path: Path) -> None:
    write_sheet(tmp_path, [row(effective_year="2025")])

    (question,) = FreshQAAdapter(tmp_path).load("test")

    assert question.answer_date is None
    assert question.metadata["effective_year"] == "2025"


def test_source_urls_lose_fragment_and_non_urls_are_skipped(tmp_path: Path) -> None:
    write_sheet(
        tmp_path,
        [
            row(
                source="https://en.wikipedia.org/wiki/A#:~:text=x\n"
                "https://en.wikipedia.org/wiki/B\nN/A"
            )
        ],
    )

    (question,) = FreshQAAdapter(tmp_path).load("test")

    assert [e.source_id for e in question.gold_evidence] == [
        "https://en.wikipedia.org/wiki/A",
        "https://en.wikipedia.org/wiki/B",
    ]
    assert all(e.text is None for e in question.gold_evidence)


def test_metadata_carries_sheet_labels(tmp_path: Path) -> None:
    write_sheet(tmp_path, [row()])

    (question,) = FreshQAAdapter(tmp_path).load("test")

    assert question.metadata["false_premise"] == "TRUE"
    assert question.metadata["num_hops"] == "one-hop"
    assert question.metadata["fact_type"] == "slow-changing"


def test_question_without_answer_is_refused(tmp_path: Path) -> None:
    write_sheet(tmp_path, [row(answer_0="", answer_1="")])

    with pytest.raises(ValueError, match="no answer"):
        list(FreshQAAdapter(tmp_path).load("test"))


def test_unknown_split_is_refused(tmp_path: Path) -> None:
    write_sheet(tmp_path, [row()])

    with pytest.raises(ValueError, match="unknown split"):
        list(FreshQAAdapter(tmp_path).load("train"))
