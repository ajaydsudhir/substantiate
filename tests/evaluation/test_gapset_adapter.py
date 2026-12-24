import json
from pathlib import Path

import pytest

from substantiate.evaluation.gapset_adapter import GapSetAdapter


def item(item_id: str, *lineages: str, status: str = "verified", **over: object):
    row: dict[str, object] = {
        "id": item_id,
        "topic": "emergent-abilities",
        "status": status,
        "question": "Do abilities emerge sharply at a threshold scale?",
        "answer_date": "2026-12-01",
        "gold_answer": "The sources disagree.",
        "answer_status": "contradictory",
        "required_independent_sources": 2,
        "gold_evidence": [
            {
                "source_id": f"https://example.org/{n}",
                "text": f"Quote {n}.",
                "tier": "primary",
                "lineage": lineage,
            }
            for n, lineage in enumerate(lineages)
        ],
    }
    row.update(over)
    return row


def write(path: Path, rows: list[dict[str, object]]) -> Path:
    path.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
    return path


def test_labels_show_corroboration_and_sufficiency(tmp_path: Path) -> None:
    path = write(
        tmp_path / "items.jsonl",
        [item("a", "arxiv:1", "arxiv:2"), item("b", "arxiv:1", "arxiv:1")],
    )

    strong, copies = GapSetAdapter(path).load("verified")

    assert strong.metadata["corroboration"] == "2"
    assert strong.metadata["sufficient"] == "true"
    assert copies.metadata["corroboration"] == "1"
    assert copies.metadata["sufficient"] == "false"


def test_credibility_is_the_best_tier_among_evidence(tmp_path: Path) -> None:
    row = item("a", "arxiv:1", "arxiv:2")
    evidence = row["gold_evidence"]
    assert isinstance(evidence, list)
    evidence[0]["tier"] = "unrated"
    evidence[1]["tier"] = "secondary"
    path = write(tmp_path / "items.jsonl", [row])

    (question,) = GapSetAdapter(path).load("verified")

    assert question.metadata["credibility"] == "secondary"
    assert question.answer_date == "2026-12-01"
    assert question.gold_answer == "The sources disagree."


def test_draft_rows_are_refused(tmp_path: Path) -> None:
    path = write(tmp_path / "items.jsonl", [item("a", "arxiv:1", status="draft")])

    with pytest.raises(ValueError, match="only verified items"):
        list(GapSetAdapter(path).load("verified"))


def test_item_without_evidence_is_refused(tmp_path: Path) -> None:
    path = write(tmp_path / "items.jsonl", [item("a")])

    with pytest.raises(ValueError, match="no gold evidence"):
        list(GapSetAdapter(path).load("verified"))


def test_unknown_answer_status_is_refused(tmp_path: Path) -> None:
    path = write(
        tmp_path / "items.jsonl",
        [item("a", "arxiv:1", answer_status="probably")],
    )

    with pytest.raises(ValueError):
        list(GapSetAdapter(path).load("verified"))


def test_only_the_verified_split_exists(tmp_path: Path) -> None:
    path = write(tmp_path / "items.jsonl", [item("a", "arxiv:1")])

    with pytest.raises(ValueError, match="only 'verified'"):
        list(GapSetAdapter(path).load("test"))
