import json
from pathlib import Path

import pytest

from substantiate.ingestion.job import read_checkpoint, run_checkpointed


class Flaky(Exception):
    """Stands in for a parser failure on one document."""


def test_fresh_run_marks_every_key_done(tmp_path: Path) -> None:
    checkpoint = tmp_path / "ck.jsonl"

    summary = run_checkpointed(
        ["a", "b"],
        lambda key: {"units": 1},
        checkpoint=checkpoint,
    )

    assert summary.done == ["a", "b"]
    assert read_checkpoint(checkpoint) == {"a": "done", "b": "done"}


def test_restart_after_a_crash_resumes_at_the_failed_key(tmp_path: Path) -> None:
    checkpoint = tmp_path / "ck.jsonl"
    calls: list[str] = []

    def crashes_on_b(key: str) -> dict[str, object]:
        calls.append(key)
        if key == "b":
            raise RuntimeError("process killed mid-document")
        return {"units": 1}

    with pytest.raises(RuntimeError):
        run_checkpointed(["a", "b", "c"], crashes_on_b, checkpoint=checkpoint)

    calls.clear()
    summary = run_checkpointed(
        ["a", "b", "c"],
        lambda key: calls.append(key) or {"units": 1},
        checkpoint=checkpoint,
    )

    assert summary.skipped == ["a"]
    assert calls == ["b", "c"]
    assert read_checkpoint(checkpoint) == {"a": "done", "b": "done", "c": "done"}


def test_expected_failure_is_recorded_and_the_run_goes_on(tmp_path: Path) -> None:
    checkpoint = tmp_path / "ck.jsonl"

    def corrupt_middle(key: str) -> dict[str, object]:
        if key == "b":
            raise Flaky("cannot parse")
        return {"units": 1}

    summary = run_checkpointed(
        ["a", "b", "c"],
        corrupt_middle,
        checkpoint=checkpoint,
        failure_types=(Flaky,),
    )

    assert summary.done == ["a", "c"]
    assert summary.failed == ["b"]
    assert read_checkpoint(checkpoint)["b"] == "failed"


def test_failed_key_is_tried_again_on_the_next_run(tmp_path: Path) -> None:
    checkpoint = tmp_path / "ck.jsonl"

    def always_fails(key: str) -> dict[str, object]:
        raise Flaky("first try")

    run_checkpointed(["b"], always_fails, checkpoint=checkpoint, failure_types=(Flaky,))

    summary = run_checkpointed(["b"], lambda key: {"units": 2}, checkpoint=checkpoint)

    assert summary.done == ["b"]
    assert summary.skipped == []


def test_cut_off_last_line_is_ignored(tmp_path: Path) -> None:
    checkpoint = tmp_path / "ck.jsonl"
    checkpoint.write_text(
        json.dumps({"key": "a", "status": "done"}) + "\n" + '{"key": "b", "sta',
        encoding="utf-8",
    )

    assert read_checkpoint(checkpoint) == {"a": "done"}


def test_missing_checkpoint_reads_as_empty(tmp_path: Path) -> None:
    assert read_checkpoint(tmp_path / "none.jsonl") == {}
