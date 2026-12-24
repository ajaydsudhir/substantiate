from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from substantiate.evaluation.hotpotqa import HotpotQAAdapter

SCHEMA = pa.schema(
    [
        ("id", pa.string()),
        ("question", pa.string()),
        ("answer", pa.string()),
        ("type", pa.string()),
        ("level", pa.string()),
        (
            "supporting_facts",
            pa.struct(
                [("title", pa.list_(pa.string())), ("sent_id", pa.list_(pa.int32()))]
            ),
        ),
        (
            "context",
            pa.struct(
                [
                    ("title", pa.list_(pa.string())),
                    ("sentences", pa.list_(pa.list_(pa.string()))),
                ]
            ),
        ),
    ]
)


def row(**over: object) -> dict[str, object]:
    base: dict[str, object] = {
        "id": "q1",
        "question": "Were Scott Derrickson and Ed Wood of the same nationality?",
        "answer": "yes",
        "type": "comparison",
        "level": "hard",
        "supporting_facts": {
            "title": ["Scott Derrickson", "Ed Wood"],
            "sent_id": [0, 1],
        },
        "context": {
            "title": ["Scott Derrickson", "Ed Wood", "Other"],
            "sentences": [
                ["Derrickson is American."],
                ["Wood was American.", "He directed films."],
                ["Unrelated."],
            ],
        },
    }
    base.update(over)
    return base


def write(root: Path, rows: list[dict[str, object]]) -> None:
    folder = root / "distractor" / "validation"
    folder.mkdir(parents=True)
    table = pa.Table.from_pylist(rows, schema=SCHEMA)
    pq.write_table(table, folder / "0000.parquet")


def test_supporting_facts_resolve_to_context_sentences(tmp_path: Path) -> None:
    write(tmp_path, [row()])

    (question,) = HotpotQAAdapter(tmp_path).load("validation")

    assert question.gold_answer == "yes"
    assert [(e.source_id, e.locator, e.text) for e in question.gold_evidence] == [
        ("Scott Derrickson", "sentence 0", "Derrickson is American."),
        ("Ed Wood", "sentence 1", "He directed films."),
    ]


def test_items_are_labelled_out_of_domain(tmp_path: Path) -> None:
    write(tmp_path, [row()])

    (question,) = HotpotQAAdapter(tmp_path).load("validation")

    assert question.metadata["domain"] == "out-of-domain"
    assert question.metadata["type"] == "comparison"
    assert question.metadata["level"] == "hard"


def test_unresolved_fact_skips_the_question_and_records_its_id(
    tmp_path: Path,
) -> None:
    bad_title = row(
        id="bad-title", supporting_facts={"title": ["Missing"], "sent_id": [0]}
    )
    bad_index = row(
        id="bad-index",
        supporting_facts={"title": ["Scott Derrickson"], "sent_id": [5]},
    )
    write(tmp_path, [bad_title, row(id="good"), bad_index])
    adapter = HotpotQAAdapter(tmp_path)

    questions = list(adapter.load("validation"))

    assert [q.id for q in questions] == ["good"]
    assert adapter.skipped == ["bad-title", "bad-index"]


def test_test_split_is_refused(tmp_path: Path) -> None:
    write(tmp_path, [row()])

    with pytest.raises(ValueError, match="hidden labels"):
        list(HotpotQAAdapter(tmp_path).load("test"))


def test_missing_files_are_reported(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        list(HotpotQAAdapter(tmp_path).load("validation"))
