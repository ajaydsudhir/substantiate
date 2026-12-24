import json
from pathlib import Path

from substantiate.jsonl import start_fresh_line


def _append(path: Path, record: dict[str, int]) -> None:
    start_fresh_line(path)
    with path.open("a", encoding="utf-8") as sink:
        sink.write(json.dumps(record) + "\n")


def test_record_after_a_cut_off_line_is_readable(tmp_path: Path) -> None:
    # Regression: the new record joined the cut-off line and was lost on resume.
    path = tmp_path / "out.jsonl"
    path.write_text('{"id": 1}\n{"id": 2', encoding="utf-8")

    _append(path, {"id": 3})

    lines = path.read_text(encoding="utf-8").splitlines()
    assert json.loads(lines[-1]) == {"id": 3}


def test_clean_file_gets_no_extra_blank_line(tmp_path: Path) -> None:
    path = tmp_path / "out.jsonl"
    _append(path, {"id": 1})
    _append(path, {"id": 2})

    assert path.read_text(encoding="utf-8").splitlines() == ['{"id": 1}', '{"id": 2}']
