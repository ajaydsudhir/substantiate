import datetime
import json
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from substantiate.evaluation.hoh import FILENAME, HoHAdapter

SCHEMA = pa.schema(
    [
        ("question", pa.string()),
        ("answer", pa.string()),
        ("last_modified_time", pa.timestamp("ns")),
        ("evidence", pa.string()),
        (
            "outdated_infos",
            pa.list_(
                pa.struct(
                    [
                        ("answer", pa.string()),
                        ("evidence", pa.string()),
                        ("last_modified_time", pa.string()),
                    ]
                )
            ),
        ),
        ("document", pa.struct([("id", pa.string()), ("title", pa.string())])),
    ]
)


def record(**overrides: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "question": "What is the median income in Otago?",
        "answer": "$39,100",
        "last_modified_time": datetime.datetime(2024, 11, 1),
        "evidence": "The median income was $39,100.",
        "outdated_infos": [
            {
                "answer": "$30,000",
                "evidence": "The median income was $30,000.",
                "last_modified_time": "2024-10-01",
            }
        ],
        "document": {"id": "100011", "title": "Otago"},
    }
    base.update(overrides)
    return base


def write_release(root: Path, rows: list[dict[str, Any]]) -> None:
    root.mkdir(parents=True, exist_ok=True)
    table = pa.Table.from_pylist(rows, schema=SCHEMA)
    pq.write_table(table, root / FILENAME)


def test_latest_answer_is_gold_and_outdated_answers_are_kept(tmp_path: Path) -> None:
    write_release(tmp_path, [record()])

    (question,) = HoHAdapter(tmp_path).load("train")

    assert question.id == "hoh-0"
    assert question.dataset == "hoh"
    assert question.gold_answer == "$39,100"
    assert question.answer_date == "2024-11-01"
    (evidence,) = question.gold_evidence
    assert evidence.source_id == "Otago"
    assert evidence.text == "The median income was $39,100."
    assert question.metadata["domain"] == "out-of-domain"
    outdated = json.loads(question.metadata["outdated_answers"])
    assert outdated == [
        {
            "answer": "$30,000",
            "date": "2024-10-01",
            "evidence": "The median income was $30,000.",
        }
    ]


def test_record_without_outdated_answers_has_empty_list(tmp_path: Path) -> None:
    write_release(tmp_path, [record(outdated_infos=[])])

    (question,) = HoHAdapter(tmp_path).load("train")

    assert json.loads(question.metadata["outdated_answers"]) == []


def test_ids_follow_file_order(tmp_path: Path) -> None:
    write_release(tmp_path, [record(answer="a"), record(answer="b")])

    ids = [q.id for q in HoHAdapter(tmp_path).load("train")]

    assert ids == ["hoh-0", "hoh-1"]


@pytest.mark.parametrize("column", ["question", "answer", "evidence"])
def test_empty_required_field_is_refused(tmp_path: Path, column: str) -> None:
    write_release(tmp_path, [record(**{column: "  "})])

    with pytest.raises(ValueError, match=f"hoh-0: empty {column}"):
        list(HoHAdapter(tmp_path).load("train"))


def test_only_the_train_split_is_offered(tmp_path: Path) -> None:
    write_release(tmp_path, [record()])

    with pytest.raises(ValueError, match="use 'train'"):
        list(HoHAdapter(tmp_path).load("test"))


def test_missing_file_is_reported(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError, match=FILENAME):
        list(HoHAdapter(tmp_path).load("train"))
