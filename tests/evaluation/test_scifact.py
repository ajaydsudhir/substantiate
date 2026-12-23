import json
from pathlib import Path

import pytest

from substantiate.domain.enums import RelationshipType
from substantiate.evaluation import scifact


def write_jsonl(path: Path, rows: list[dict[str, object]]) -> None:
    path.write_text("\n".join(json.dumps(r) for r in rows) + "\n")


def write_release(root: Path) -> None:
    write_jsonl(
        root / "corpus.jsonl",
        [
            {
                "doc_id": 1,
                "title": "A study",
                "abstract": ["First sentence.", "Second sentence.", "Third."],
            }
        ],
    )
    write_jsonl(
        root / "claims_dev.jsonl",
        [
            {
                "id": 10,
                "claim": "The study found an effect.",
                "evidence": {"1": [{"label": "SUPPORT", "sentences": [0, 1]}]},
            },
            {
                "id": 11,
                "claim": "The study found no effect.",
                "evidence": {"1": [{"label": "CONTRADICT", "sentences": [2]}]},
            },
            {"id": 12, "claim": "Unrelated.", "evidence": {}},
        ],
    )


def test_pairs_join_rationale_sentences_and_map_labels(tmp_path: Path) -> None:
    write_release(tmp_path)

    support, contradict = list(scifact.pairs(tmp_path, split="dev"))

    assert support.gold is RelationshipType.SUPPORTS
    assert support.evidence_text == "First sentence. Second sentence."
    assert support.evidence_ref == "1:[0, 1]"
    assert contradict.gold is RelationshipType.CONTRADICTS
    assert contradict.evidence_text == "Third."


def test_claims_without_evidence_are_skipped_not_labelled(tmp_path: Path) -> None:
    write_release(tmp_path)
    assert len(list(scifact.pairs(tmp_path, split="dev"))) == 2


def test_questions_carry_rationale_as_gold_evidence(tmp_path: Path) -> None:
    write_release(tmp_path)
    questions = list(scifact.questions(tmp_path, split="dev"))
    assert [q.id for q in questions] == ["10", "11"]
    assert questions[0].gold_evidence[0].text == "First sentence. Second sentence."


def test_test_split_is_refused_because_labels_are_hidden(tmp_path: Path) -> None:
    write_release(tmp_path)
    with pytest.raises(ValueError, match="hidden labels"):
        list(scifact.pairs(tmp_path, split="test"))
