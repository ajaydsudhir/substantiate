from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from substantiate.evaluation.vidore import load

BOX = pa.struct(
    [
        ("annotator", pa.int64()),
        ("x1", pa.int64()),
        ("x2", pa.int64()),
        ("y1", pa.int64()),
        ("y2", pa.int64()),
    ]
)


def write_fixture(root: Path) -> None:
    for folder in ("queries", "qrels", "corpus"):
        (root / folder).mkdir(parents=True)
    pq.write_table(
        pa.table(
            {
                "query_id": [0, 1],
                "query": ["Did revenue grow?", "How many shares?"],
                "answer": ["Yes, by 5%.", "1.2 million."],
            }
        ),
        root / "queries" / "test-00000.parquet",
    )
    pq.write_table(
        pa.table(
            {
                "query_id": [0, 0, 1, 1],
                "corpus_id": [10, 11, 10, 12],
                "score": [2, 0, 1, 0],
                "bounding_boxes": pa.array(
                    [
                        [{"annotator": 2, "x1": 75, "x2": 821, "y1": 665, "y2": 1033}],
                        [],
                        [],
                        [],
                    ],
                    type=pa.list_(BOX),
                ),
            }
        ),
        root / "qrels" / "test-00000.parquet",
    )
    pq.write_table(
        pa.table(
            {
                "corpus_id": [10, 11, 12],
                "doc_id": ["jpmorgan_2024", "jpmorgan_2024", "other"],
                "page_number_in_doc": [3, 4, 0],
            }
        ),
        root / "corpus" / "test-00000.parquet",
    )


def test_each_query_maps_to_gold_evidence_with_bbox(tmp_path: Path) -> None:
    write_fixture(tmp_path)

    questions = list(load(tmp_path, subset="finance_en"))

    assert [q.id for q in questions] == ["0", "1"]
    first = questions[0]
    assert first.dataset == "vidore-v3:finance_en"
    assert first.gold_answer == "Yes, by 5%."
    (evidence,) = first.gold_evidence
    assert evidence.source_id == "jpmorgan_2024"
    assert evidence.locator == "page 3"
    assert evidence.bbox == (75.0, 665.0, 821.0, 1033.0)


def test_score_one_without_box_gives_evidence_without_bbox(tmp_path: Path) -> None:
    write_fixture(tmp_path)

    second = list(load(tmp_path, subset="finance_en"))[1]

    # Query 1: corpus 10 has score 1 and no box; corpus 12 has score 0 and is not gold.
    (evidence,) = second.gold_evidence
    assert evidence.source_id == "jpmorgan_2024"
    assert evidence.bbox is None
    assert second.gold_answer == "1.2 million."


def test_missing_folder_is_a_clear_error(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError, match="no parquet files"):
        list(load(tmp_path, subset="finance_en"))
