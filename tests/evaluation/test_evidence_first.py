"""Step 257 harness: corpus, sidecar records and summary arithmetic. No model call."""

import json
from datetime import date
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from typing import cast
from uuid import uuid4

from substantiate.domain.budget import Budget, Limits
from substantiate.domain.enums import (
    Modality,
    RelationshipType,
    SourceType,
    VerificationStatus,
)
from substantiate.domain.investigation import Stage
from substantiate.evaluation import evidence_first as ef
from substantiate.evaluation.dataset import Question
from substantiate.llm.types import Usage
from substantiate.orchestration.run import InvestigationResult

ARXIV_PAGE = """[2206.07682] Emergent Abilities
Abstract:We consider an ability to be emergent. Thus, it is hard to predict.
Comments: | 19 pages
Submitted on 15 Jun 2022 (v1), last revised 26 Oct 2022
"""
OLD_PAGE = """[2001.08361] Scaling
Abstract:Larger models are sample-efficient.
Comments: | 19 pages
From: Samuel [view email] [v1] Thu, 23 Jan 2020 03:59:20 UTC (1,520 KB)
"""


def _question(qid: str, status: str) -> Question:
    return Question(
        id=qid,
        dataset="gapset",
        text="Does X hold?",
        gold_evidence=(),
        gold_answer="gold",
        answer_date="2026-12-26",
        metadata={"answer_status": status},
    )


def test_abstract_and_dates_are_read_from_the_snapshot() -> None:
    assert ef.abstract_of(ARXIV_PAGE) == (
        "We consider an ability to be emergent. Thus, it is hard to predict."
    )
    assert ef.published_on(ARXIV_PAGE) == date(2022, 6, 15)
    assert ef.published_on(OLD_PAGE) == date(2020, 1, 23)
    assert ef.published_on("no date here") is None


def test_corpus_has_one_abstract_per_snapshot_and_skips_refused_sources(
    tmp_path: Path,
) -> None:
    snapshots = tmp_path / "snapshots"
    snapshots.mkdir()
    (snapshots / "aaa.txt").write_text(ARXIV_PAGE, encoding="utf-8")
    manifest = tmp_path / "manifest.json"
    manifest.write_text(
        json.dumps(
            [
                {
                    "url": "https://arxiv.org/abs/2206.07682",
                    "status": "snapshot",
                    "sha256": "aaa",
                },
                {
                    "url": "https://doi.org/10.1/x",
                    "status": "refused",
                    "reason": "robots",
                },
            ]
        ),
        encoding="utf-8",
    )

    corpus = ef.build_corpus(manifest, snapshots)

    assert len(corpus) == 1
    item = corpus[0]
    assert item.facts.origin == "https://arxiv.org/abs/2206.07682"
    assert item.facts.published_on == date(2022, 6, 15)
    assert item.indexed.evidence_id == item.evidence.id
    assert "emergent" in item.evidence.content


def test_pipeline_record_marks_a_claim_supported_only_by_a_supporting_verdict() -> None:
    claim_ok, claim_bad = uuid4(), uuid4()
    result = SimpleNamespace(
        answer="text",
        answer_status=SimpleNamespace(value="limited"),
        answer_claim_ids=(claim_ok, claim_bad),
        answer_confidence="low",
        relationships=(
            SimpleNamespace(
                claim_id=claim_ok,
                relationship_type=RelationshipType.SUPPORTS,
                verification_status=VerificationStatus.SUPPORTED,
            ),
            SimpleNamespace(
                claim_id=claim_bad,
                relationship_type=RelationshipType.CONTRADICTS,
                verification_status=VerificationStatus.CONTRADICTED,
            ),
        ),
        trace=(
            SimpleNamespace(
                stage=Stage.ANSWER,
                decision={"sentences": 1, "drafted": True, "citations_ok": True},
            ),
        ),
    )
    record = ef._pipeline_record(
        _question("q1", "limited"), cast(InvestigationResult, result), 1.2345
    )

    assert record["status"] == "limited"
    assert record["gold_status"] == "limited"
    assert [c["supported"] for c in record["answer_claims"]] == [True, False]
    assert record["drafted"] is True
    assert record["seconds"] == round(1.2345, 3)


def test_variant_writes_a_sidecar_record_and_charges_the_budget(tmp_path: Path) -> None:
    details = tmp_path / "details.jsonl"
    result = SimpleNamespace(
        answer="ok",
        answer_status=SimpleNamespace(value="none"),
        answer_claim_ids=(),
        answer_confidence="none",
        relationships=(),
        trace=(),
        spent=Usage(),
        generator_model="anthropic/claude-haiku-5-5",
    )
    variant = ef.EvidenceFirstVariant(
        lambda query, limits: cast(InvestigationResult, result), details
    )
    budget = Budget(
        limits=Limits(
            max_tokens=1000, max_cost_usd=Decimal("1"), max_calls=10, max_seconds=100.0
        )
    )

    answer = variant.answer(_question("q2", "none"), budget=budget)

    assert answer.text == "ok"
    assert answer.generator == "anthropic/claude-haiku-5-5"
    record = json.loads(details.read_text(encoding="utf-8").splitlines()[0])
    assert record["question_id"] == "q2"
    assert record["status"] == "none"


def test_summary_counts_agreement_and_abstention_per_gold_status(
    tmp_path: Path,
) -> None:
    gold = [_question("a", "insufficient"), _question("b", "limited")]
    details = [
        {
            "question_id": "a",
            "gold_status": "insufficient",
            "status": "insufficient",
            "answer_claims": [],
            "drafted": None,
            "seconds": 2.0,
        },
        {
            "question_id": "b",
            "gold_status": "limited",
            "status": "contradictory",
            "answer_claims": [
                {"claim_id": "c", "supported": True},
                {"claim_id": "d", "supported": False},
            ],
            "drafted": True,
            "seconds": 4.0,
        },
    ]
    (tmp_path / ef.DETAILS).write_text(
        "\n".join(json.dumps(r) for r in details), encoding="utf-8"
    )
    answers = [
        {"question_id": "a", "variant": "evidence-first", "cost_usd": "0.01"},
        {"question_id": "b", "variant": "evidence-first", "cost_usd": "0.03"},
    ]
    (tmp_path / "gapset.evidence-first.jsonl").write_text(
        "\n".join(json.dumps(r) for r in answers), encoding="utf-8"
    )

    summary = ef.summarise(tmp_path, gold, "gapset")

    insufficient = summary["per_gold_status"]["insufficient"]["evidence_first"]
    limited = summary["per_gold_status"]["limited"]["evidence_first"]
    assert insufficient["status_agreement"] == 1.0
    assert insufficient["abstention_rate"] == 1.0
    assert limited["status_agreement"] == 0.0
    assert limited["abstention_rate"] == 0.0
    assert limited["citation_pass_share"] == 0.5
    assert limited["unsupported_sentence_rate"] == 0.5
    assert limited["mean_cost_usd"] == "0.03"
    assert summary["questions_scored"] == 2


def _scifact_root(tmp_path: Path) -> Path:
    root = tmp_path / "scifact"
    root.mkdir()
    corpus = [
        {"doc_id": 7, "title": "Title A.", "abstract": ["First sentence.", "Second."]},
        {"doc_id": 8, "title": "Title B.", "abstract": []},
    ]
    claims = [
        {"id": 1, "claim": "No evidence here.", "evidence": {}, "cited_doc_ids": []},
        {
            "id": 2,
            "claim": "Claim with rationale.",
            "evidence": {"7": [{"sentences": [1], "label": "SUPPORT"}]},
            "cited_doc_ids": [7],
        },
    ]
    (root / "corpus.jsonl").write_text(
        "\n".join(json.dumps(r) for r in corpus), encoding="utf-8"
    )
    (root / "claims_dev.jsonl").write_text(
        "\n".join(json.dumps(r) for r in claims), encoding="utf-8"
    )
    return root


def test_scifact_corpus_is_one_undated_item_per_document(tmp_path: Path) -> None:
    items = ef.build_corpus_scifact(_scifact_root(tmp_path))
    assert [i.facts.origin for i in items] == ["scifact:7", "scifact:8"]
    assert items[0].indexed.content == "Title A. First sentence. Second."
    assert all(i.facts.published_on is None for i in items)
    assert items[0].evidence.source_id != items[1].evidence.source_id


def test_scifact_gold_skips_claims_without_rationale(tmp_path: Path) -> None:
    gold = ef.scifact_gold(_scifact_root(tmp_path), size=20)
    assert [q.id for q in gold] == ["2"]
    assert gold[0].metadata == {}  # no gold status to score against


def test_summary_without_gold_status_groups_all_and_skips_agreement(
    tmp_path: Path,
) -> None:
    gold = [Question(id="s", dataset="scifact", text="Claim?", gold_evidence=())]
    details = [
        {
            "question_id": "s",
            "gold_status": None,
            "status": "limited",
            "answer_claims": [{"claim_id": "c", "supported": True}],
            "drafted": True,
            "seconds": 1.0,
        }
    ]
    (tmp_path / ef.DETAILS).write_text(
        "\n".join(json.dumps(r) for r in details), encoding="utf-8"
    )
    (tmp_path / "scifact.evidence-first.jsonl").write_text(
        json.dumps(
            {"question_id": "s", "variant": "evidence-first", "cost_usd": "0.02"}
        )
        + "\n",
        encoding="utf-8",
    )

    summary = ef.summarise(tmp_path, gold, "scifact")

    assert list(summary["per_gold_status"]) == ["all"]
    assert summary["per_gold_status"]["all"]["n"] == 1
    evidence_first = summary["per_gold_status"]["all"]["evidence_first"]
    assert evidence_first["status_agreement"] is None
    assert summary["status_agreement_ci"] is None
    assert summary["questions_scored"] == 0


def test_malformed_reply_is_recorded_as_error_and_the_run_continues(
    tmp_path: Path,
) -> None:
    from substantiate.llm.types import MalformedOutputError

    details = tmp_path / "details.jsonl"

    def broken(query: str, limits: object) -> InvestigationResult:
        raise MalformedOutputError("reply does not match schema")

    variant = ef.EvidenceFirstVariant(broken, details)
    budget = Budget(
        limits=Limits(
            max_tokens=1000, max_cost_usd=Decimal("1"), max_calls=10, max_seconds=100.0
        )
    )

    answer = variant.answer(_question("q3", "limited"), budget=budget)

    assert answer.text == ""
    assert answer.budget is budget  # a failed item charges nothing
    record = json.loads(details.read_text(encoding="utf-8").splitlines()[0])
    assert record["status"] == "error"
    assert record["gold_status"] == "limited"
    assert "schema" in record["error"]


def test_token_f1_ignores_case_punctuation_and_articles() -> None:
    assert ef.token_f1("The Eiffel Tower!", "eiffel tower") == 1.0


def test_token_f1_partial_overlap_and_no_overlap() -> None:
    # prediction 3 tokens, gold 2 tokens, 2 common: P=2/3, R=1, F1=0.8
    assert round(ef.token_f1("paris is big", "paris big"), 3) == 0.8
    assert ef.token_f1("london", "paris") == 0.0


def test_token_f1_empty_prediction_scores_zero() -> None:
    assert ef.token_f1("", "paris") == 0.0


def test_hotpotqa_corpus_keeps_gold_and_distractor_paragraphs_once(tmp_path) -> None:
    import pyarrow as pa
    import pyarrow.parquet as pq

    context_type = pa.struct(
        [
            ("title", pa.list_(pa.string())),
            ("sentences", pa.list_(pa.list_(pa.string()))),
        ]
    )
    rows = [
        {
            "id": "q1",
            "context": {
                "title": ["Paris", "Lyon"],
                "sentences": [["Paris is in France."], ["Lyon is a city."]],
            },
        },
        {
            "id": "q2",
            "context": {
                "title": ["Paris", "Nice"],
                "sentences": [["Paris is in France."], ["Nice is on the coast."]],
            },
        },
        {  # not selected: must not enter the corpus
            "id": "q3",
            "context": {"title": ["Rome"], "sentences": [["Rome is old."]]},
        },
    ]
    folder = tmp_path / "distractor" / "validation"
    folder.mkdir(parents=True)
    pq.write_table(
        pa.Table.from_pylist(
            rows, schema=pa.schema([("id", pa.string()), ("context", context_type)])
        ),
        folder / "0000.parquet",
    )
    questions = [
        Question(id="q1", dataset="hotpotqa", text="Where is Paris?"),
        Question(id="q2", dataset="hotpotqa", text="Is Nice coastal?"),
    ]

    items = ef.build_corpus_hotpotqa(questions, root=tmp_path)

    origins = sorted(item.facts.origin for item in items)
    assert origins == ["hotpotqa:Lyon", "hotpotqa:Nice", "hotpotqa:Paris"]
    assert all(item.facts.source_type == SourceType.WIKI_ARTICLE for item in items)
    assert all(item.evidence.modality == Modality.TEXT for item in items)
