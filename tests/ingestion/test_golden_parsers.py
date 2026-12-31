"""Golden tests for text-based parsers (tasks 2.6, 2.7, 2.11).

Each input in tests/ingestion/golden/inputs is parsed, and every element's fields are
compared with tests/ingestion/golden/expected/<name>.json. A change in a parser's output
shows up as a diff here. To update an expected file after an intended change, run this
test module with GOLDEN_UPDATE=1 and review the diff before committing.
"""

import json
import os
from pathlib import Path
from typing import Any

import pytest

from substantiate.ingestion.elements import Element
from substantiate.ingestion.parsers.email import EmailParser
from substantiate.ingestion.parsers.tabular import CsvParser
from substantiate.ingestion.parsers.text import TextParser

GOLDEN = Path(__file__).parent / "golden"
PARSERS = {
    "sample.md": TextParser(),
    "sample.html": TextParser(),
    "sample.txt": TextParser(),
    "sample.csv": CsvParser(),
    "sample.tsv": CsvParser(),
    "sample.eml": EmailParser(),
    "sample.mbox": EmailParser(),
}


def _dump(elements: list[Element]) -> list[dict[str, Any]]:
    return [
        {
            "text": e.text,
            "modality": e.modality.value,
            "section": e.section,
            "page": e.page,
            "parent": e.parent,
            "cell_range": e.cell_range,
            "line_range": list(e.line_range) if e.line_range else None,
        }
        for e in elements
    ]


@pytest.mark.parametrize("name", sorted(PARSERS))
def test_parser_output_matches_golden(name: str) -> None:
    data = (GOLDEN / "inputs" / name).read_bytes()
    actual = _dump(PARSERS[name].parse(data, name))
    expected_path = GOLDEN / "expected" / f"{name}.json"
    if os.environ.get("GOLDEN_UPDATE") == "1":
        expected_path.write_text(
            json.dumps(actual, indent=2, ensure_ascii=False) + "\n"
        )
    expected = json.loads(expected_path.read_text())
    assert actual == expected
