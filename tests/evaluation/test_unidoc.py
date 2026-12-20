from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from substantiate.evaluation.unidoc import load


def write_domain(root: Path, domain: str) -> None:
    (root / "data").mkdir(parents=True, exist_ok=True)
    pq.write_table(
        pa.table(
            {
                "question": ["What is the revenue growth?"],
                "answer": ["24.7%"],
                "gt_image_paths": [["images/finance/1/1_page_0014.png"]],
                "question_type": ["comparison"],
                "answer_type": ["text_only"],
                "domain": [domain],
                "longdoc_image_paths": [["images/finance/1/1_page_0001.png"]],
            }
        ),
        root / "data" / f"{domain}-00000-of-00001.parquet",
    )


def test_questions_carry_ground_truth_pages_and_metadata(tmp_path: Path) -> None:
    write_domain(tmp_path, "finance")

    (question,) = list(load(tmp_path, domain="finance"))

    assert question.id == "finance-0"
    assert question.dataset == "unidoc-bench:finance"
    assert question.gold_answer == "24.7%"
    assert [e.source_id for e in question.gold_evidence] == [
        "images/finance/1/1_page_0014.png"
    ]
    assert question.metadata == {
        "question_type": "comparison",
        "answer_type": "text_only",
    }


def test_missing_domain_is_a_clear_error(tmp_path: Path) -> None:
    write_domain(tmp_path, "finance")

    with pytest.raises(FileNotFoundError, match="no parquet file for domain legal"):
        list(load(tmp_path, domain="legal"))
