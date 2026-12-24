"""B2 and B3 on the ViDoRe finance dev questions: answers, citations and entailment.

Per question and variant: a strong-tier answer (B3 also verifies each retrieved
passage on the cheap tier), one judge call for correctness, then one verifier
call per passage the answer was given, checking the answer body against it.
Paid. Output goes to data/runs/ (git-ignored).

Metrics: judged accuracy; citation precision (share of passages given to the
answerer that sit on a gold page, no model call); and unsupported-citation rate
under the strict and lenient readings of "supported" (ADR 0007 strictness).
A variant that abstains gives no passages, so its citation metrics skip it.

Resume: answers, verdicts and entailment checks already on disk are not asked
again. The budget cap is per invocation; a restart is not charged for earlier work.

    uv run --group ml python -m substantiate.evaluation.verified_rag_bench --cap-usd 2
"""

import argparse
import json
from collections.abc import Sequence
from decimal import Decimal
from pathlib import Path
from typing import Any
from uuid import NAMESPACE_URL, UUID, uuid5

from sqlalchemy import select
from sqlalchemy.orm import Session

from substantiate.domain.budget import Budget, BudgetExceeded, Limits
from substantiate.domain.claims import Claim
from substantiate.domain.enums import Modality, SourceType
from substantiate.evaluation import vidore
from substantiate.evaluation.b0 import (
    GENERATOR_MODEL,
    _grade,
    _read_lines,
    read_answers,
)
from substantiate.evaluation.baselines import (
    RagVariant,
    VerifiedRagVariant,
    evidence_from_passage,
)
from substantiate.evaluation.bootstrap import (
    bootstrap_mean_ci,
    paired_bootstrap_difference,
)
from substantiate.evaluation.dataset import Question
from substantiate.evaluation.judge import JUDGE_MODEL, AnswerJudge, pinned_judge_client
from substantiate.evaluation.retrieval_bench import (
    DEV_SIZE,
    SEED,
    VIDORE_ROOT,
    VIDORE_SUBSET,
    CachedScorer,
    variants,
)
from substantiate.evaluation.runner import VariantAnswer, run_variant, sample_questions
from substantiate.ingestion.vidore_corpus import read_documents, source_for
from substantiate.jsonl import start_fresh_line
from substantiate.llm.client import StructuredClient
from substantiate.llm.litellm_completer import LiteLLMCompleter
from substantiate.llm.retry import RetryingCompleter
from substantiate.llm.tiers import load_tier_models
from substantiate.llm.types import LLMClient, Tier
from substantiate.retrieval.dense import DenseRetriever
from substantiate.retrieval.keyword import Bm25Retriever, IndexedEvidence
from substantiate.retrieval.rerank import CrossEncoderScorer, ScoringReranker
from substantiate.settings import Settings
from substantiate.storage.engine import make_engine
from substantiate.storage.orm import EvidenceRow, SourceRow
from substantiate.verification.relationship import VerificationFailed, verify_pair

OUT_DIR = Path("data/runs")
SUMMARY_FILE = "verified-rag-dev.json"
# Same verifier model as the calibration run. tiers.yaml lists Gemini first, and
# no Gemini key is set, so the cheap tier must be overridden here (ADR 0012 pending).
DEFAULT_CHEAP_MODEL = "anthropic/claude-haiku-5-5"
SUPPORTED = "supported"
PARTIAL = "partially_supported"
FAILED = "failed"


class _Recorded:
    """Wraps a variant: writes what it was given and the body it wrote, per answer.

    The sidecar is written before run_variant writes the answer, so it always
    covers every answer on disk. A repeated question keeps its last line.
    """

    def __init__(
        self,
        inner: RagVariant | VerifiedRagVariant,
        *,
        key_of: dict[UUID, str],
        path: Path,
    ) -> None:
        self._inner = inner
        self._key_of = key_of
        self._path = path
        self.name = inner.name
        self.budget: Budget | None = None

    def answer(self, question: Question, *, budget: Budget) -> VariantAnswer:
        result = self._inner.answer(question, budget=budget)
        row = {
            "question_id": question.id,
            "body": self._inner.last_body,
            "passages": [
                {
                    "id": str(hit.evidence_id),
                    "content": hit.content,
                    "page": self._key_of.get(hit.evidence_id, "other"),
                }
                for hit in self._inner.last_passages
            ],
        }
        start_fresh_line(self._path)
        with self._path.open("a", encoding="utf-8") as sink:
            sink.write(json.dumps(row) + "\n")
        self.budget = result.budget
        return result


def _latest_by_question(path: Path) -> dict[str, dict[str, Any]]:
    return {str(row["question_id"]): row for row in _read_lines(path)}


def _entail(
    questions: Sequence[Question],
    passages: dict[str, dict[str, Any]],
    *,
    client: LLMClient,
    budget: Budget,
    path: Path,
) -> tuple[Budget, str | None]:
    """Check the answer body against each passage it was given, cheap tier."""
    done = {(row["question_id"], row["passage_id"]) for row in _read_lines(path)}
    start_fresh_line(path)
    with path.open("a", encoding="utf-8") as sink:
        for question in questions:
            record = passages.get(question.id)
            if record is None or not record["body"]:
                continue  # abstained: nothing was cited
            claim = Claim(
                id=uuid5(NAMESPACE_URL, f"verified-rag-dev/{question.id}/body"),
                investigation_id=uuid5(
                    NAMESPACE_URL, f"verified-rag-dev/{question.id}"
                ),
                text=str(record["body"]),
                claim_type="answer",
            )
            for passage in record["passages"]:
                if (str(question.id), passage["id"]) in done:
                    continue
                evidence = evidence_from_passage(
                    UUID(passage["id"]), str(passage["content"])
                )
                try:
                    relationship, budget = verify_pair(
                        claim, evidence, client=client, budget=budget
                    )
                    status = str(relationship.verification_status)
                except VerificationFailed as failed:
                    budget = failed.budget
                    status = FAILED
                except BudgetExceeded as error:
                    return error.budget or budget, str(error)
                sink.write(
                    json.dumps(
                        {
                            "question_id": str(question.id),
                            "passage_id": passage["id"],
                            "status": status,
                        }
                    )
                    + "\n"
                )
    return budget, None


def _interval(values: Sequence[float], seed: int) -> dict[str, float] | None:
    if not values:
        return None
    interval = bootstrap_mean_ci(values, seed=seed)
    return {"mean": interval.mean, "ci_low": interval.low, "ci_high": interval.high}


def _metrics(
    questions: Sequence[Question],
    *,
    verdicts: dict[str, str],
    passages: dict[str, dict[str, Any]],
    entailment: list[dict[str, Any]],
    gold: dict[str, set[str]],
    seed: int,
) -> dict[str, Any]:
    graded = [q for q in questions if q.id in verdicts]
    correct = [1.0 if verdicts[q.id] == "correct" else 0.0 for q in graded]
    answered = [q for q in questions if passages.get(q.id, {}).get("body")]
    precision: list[float] = []
    for question in answered:
        given = passages[question.id]["passages"]
        if given and question.id in gold:
            on_gold = sum(p["page"] in gold[question.id] for p in given)
            precision.append(on_gold / len(given))
    by_passage: dict[str, list[str]] = {}
    for row in entailment:
        if row["status"] != FAILED:
            by_passage.setdefault(row["question_id"], []).append(row["status"])
    strict: list[float] = []
    lenient: list[float] = []
    any_strict: list[float] = []
    any_lenient: list[float] = []
    for statuses in by_passage.values():
        strict.append(sum(s != SUPPORTED for s in statuses) / len(statuses))
        lenient.append(
            sum(s not in (SUPPORTED, PARTIAL) for s in statuses) / len(statuses)
        )
        # Answer level: one supporting passage is enough. A correct answer often
        # draws on several passages, so per-passage support alone is too harsh.
        any_strict.append(float(SUPPORTED in statuses))
        any_lenient.append(float(SUPPORTED in statuses or PARTIAL in statuses))
    return {
        "questions": len(questions),
        "graded": len(graded),
        "accuracy": _interval(correct, seed),
        "accuracy_values": correct,
        "answered": len(answered),
        "abstained": len(questions) - len(answered),
        "citation_precision": _interval(precision, seed),
        "passages_per_answer": (
            sum(len(passages[q.id]["passages"]) for q in answered) / len(answered)
            if answered
            else None
        ),
        "unsupported_strict": _interval(strict, seed),
        "unsupported_lenient": _interval(lenient, seed),
        "answer_with_supporting_passage_strict": _interval(any_strict, seed),
        "answer_with_supporting_passage_lenient": _interval(any_lenient, seed),
        "entailment_checks": len(entailment),
        "entailment_failed": sum(r["status"] == FAILED for r in entailment),
    }


def run_dev(
    questions: Sequence[Question],
    *,
    variants_by_name: dict[str, RagVariant | VerifiedRagVariant],
    key_of: dict[UUID, str],
    gold: dict[str, set[str]],
    client: LLMClient,
    judge: AnswerJudge,
    budget: Budget,
    out_dir: Path,
    seed: int,
) -> dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    stopped: list[str] = []
    results: dict[str, Any] = {}
    for name, inner in variants_by_name.items():
        slug = name.lower()
        passages_path = out_dir / f"verified-rag-dev.{slug}.passages.jsonl"
        recorded = _Recorded(inner, key_of=key_of, path=passages_path)
        answer_run = run_variant(
            recorded,
            questions,
            output=out_dir / f"verified-rag-dev.{slug}.answers.jsonl",
            budget=budget,
            seed=seed,
        )
        budget = recorded.budget or budget
        if answer_run.stopped_reason:
            stopped.append(f"{name} answers: {answer_run.stopped_reason}")

        answers = read_answers(out_dir / f"verified-rag-dev.{slug}.answers.jsonl")
        budget, grade_stop = _grade(
            questions,
            answers,
            judge,
            budget,
            out_dir / f"verified-rag-dev.{slug}.verdicts.jsonl",
        )
        if grade_stop:
            stopped.append(f"{name} grading: {grade_stop}")
        verdicts = {
            str(row["question_id"]): str(row["label"])
            for row in _read_lines(out_dir / f"verified-rag-dev.{slug}.verdicts.jsonl")
        }

        passages = _latest_by_question(passages_path)
        entail_path = out_dir / f"verified-rag-dev.{slug}.entailment.jsonl"
        budget, entail_stop = _entail(
            questions, passages, client=client, budget=budget, path=entail_path
        )
        if entail_stop:
            stopped.append(f"{name} entailment: {entail_stop}")

        results[name] = _metrics(
            questions,
            verdicts=verdicts,
            passages=passages,
            entailment=_read_lines(entail_path),
            gold=gold,
            seed=seed,
        )
    b2_values = results["B2"]["accuracy_values"]
    b3_values = results["B3"]["accuracy_values"]
    # Paired only when both variants were graded on the same questions. A stopped
    # run can leave them unequal; then no difference is reported, not an error.
    paired = (
        paired_bootstrap_difference(b3_values, b2_values, seed=seed)
        if len(b2_values) == len(b3_values) and b2_values
        else None
    )
    for result in results.values():
        del result["accuracy_values"]
    return {
        "dataset": f"vidore-v3:{VIDORE_SUBSET}",
        "size": len(questions),
        "seed": seed,
        "generator_model": GENERATOR_MODEL,
        "variants": results,
        "accuracy_difference_b3_minus_b2": (
            {"mean": paired.mean, "ci_low": paired.low, "ci_high": paired.high}
            if paired
            else None
        ),
        "spent_usd": str(budget.spent.cost_usd),
        "stopped": stopped,
    }


def knowledge_base(
    session: Session, doc_for_origin: dict[str, str]
) -> tuple[list[IndexedEvidence], dict[UUID, str]]:
    """Index every evidence row, and map each row to its `doc|page` key."""
    rows = session.execute(
        select(
            EvidenceRow.id,
            EvidenceRow.content,
            EvidenceRow.modality,
            EvidenceRow.location,
            SourceRow.origin,
            SourceRow.source_type,
            SourceRow.published_on,
        ).join(SourceRow, SourceRow.id == EvidenceRow.source_id)
    ).all()
    kb = [
        IndexedEvidence(
            evidence_id=row.id,
            content=row.content,
            source_type=SourceType(row.source_type),
            published_on=row.published_on,
            modality=Modality(row.modality),
        )
        for row in rows
    ]
    key_of: dict[UUID, str] = {}
    for row in rows:
        doc = doc_for_origin.get(row.origin)
        page = (row.location or {}).get("page")
        if doc is not None and page is not None:
            key_of[row.id] = f"{doc}|{page}"
    return kb, key_of


def _gold_pages(questions: Sequence[Question]) -> dict[str, set[str]]:
    """Gold keys as `doc|page`, the same keys retrieval_bench uses."""
    gold: dict[str, set[str]] = {}
    for question in questions:
        keys = {
            f"{item.source_id}|{int(item.locator.split()[1]) + 1}"
            for item in question.gold_evidence
            if item.locator and item.locator.startswith("page ")
        }
        if keys:
            gold[question.id] = keys
    return gold


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="B2 vs B3 dev run.")
    parser.add_argument("--cap-usd", type=Decimal, required=True)
    parser.add_argument("--size", type=int, default=DEV_SIZE)
    parser.add_argument("--seed", type=int, default=SEED)
    parser.add_argument("--cheap-model", default=DEFAULT_CHEAP_MODEL)
    parser.add_argument("--dataset-root", type=Path, default=VIDORE_ROOT)
    parser.add_argument("--out-dir", type=Path, default=OUT_DIR)
    args = parser.parse_args(argv)

    from substantiate.ingestion.embedding import SentenceTransformerEmbedder

    questions = sample_questions(
        list(vidore.load(args.dataset_root, subset=VIDORE_SUBSET)), args.size, args.seed
    )
    infos = read_documents(args.dataset_root / "documents_metadata")
    doc_for_origin = {source_for(info).origin: doc_id for doc_id, info in infos.items()}
    gold = _gold_pages(questions)

    completer = RetryingCompleter(LiteLLMCompleter())
    models = {**load_tier_models(), Tier.CHEAP: (args.cheap_model,)}
    client = StructuredClient(
        completer=completer, models=models, max_output_tokens=2048
    )
    judge = AnswerJudge(client=pinned_judge_client(completer))
    budget = Budget(
        limits=Limits(
            # The USD cap binds. A 2M token cap stopped the first run during
            # B3's entailment checks. The run resumes from disk, so a rerun
            # does not repeat finished work.
            max_tokens=50_000_000,
            max_cost_usd=args.cap_usd,
            max_calls=5_000,
            max_seconds=4 * 3600.0,
        )
    )

    engine = make_engine(Settings().database_url)
    with Session(engine) as session:
        kb, key_of = knowledge_base(session, doc_for_origin)
        embedder = SentenceTransformerEmbedder()
        dense = DenseRetriever(session, embedder)
        keyword = Bm25Retriever(kb)
        reranker = ScoringReranker(CachedScorer(CrossEncoderScorer()))
        hybrid = variants(keyword, dense, reranker)["B2 full"]
        report = run_dev(
            questions,
            variants_by_name={
                "B2": RagVariant(client, hybrid, name="B2"),
                "B3": VerifiedRagVariant(client, hybrid),
            },
            key_of=key_of,
            gold=gold,
            client=client,
            judge=judge,
            budget=budget,
            out_dir=args.out_dir,
            seed=args.seed,
        )
    engine.dispose()
    report["judge_model"] = JUDGE_MODEL
    report["verifier_model"] = args.cheap_model
    report["cap_usd"] = str(args.cap_usd)
    (args.out_dir / SUMMARY_FILE).write_text(
        json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
