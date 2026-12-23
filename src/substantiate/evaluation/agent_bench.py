"""Dev-subset run of B3 to B6 on ViDoRe finance, local index as the only source.

Run from the repository root. The ml group is needed for the dense stage and reranker:

    uv run --group ml python -m substantiate.evaluation.agent_bench --cap-usd 2.00

All four variants see the same questions and the same B2 hybrid index (k = 5), so no
web search runs and no search cost is spent. The total cap is split: 70% for answers
(a quarter each for B3 to B6) and 30% for grading. The runner stops a variant when its
share is spent and keeps what it has, so a capped run is partial and says so.

This corpus has no publication dates, so every evidence item is undated and the
sufficiency rule's date check fails for every claim. The results say so.
"""

import argparse
import json
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from substantiate.agents.interfaces import Worker
from substantiate.agents.retriever_worker import RetrieverWorker
from substantiate.domain.budget import Budget, Limits
from substantiate.domain.enums import Modality, SourceType
from substantiate.domain.evidence import Evidence
from substantiate.evaluation import vidore
from substantiate.evaluation.agent_b4 import ITERATION_LIMIT, single_agent_variant
from substantiate.evaluation.agent_b5 import orchestrator_variant
from substantiate.evaluation.agent_b6 import contradiction_variant
from substantiate.evaluation.b0 import _grade, _read_lines
from substantiate.evaluation.baselines import VerifiedRagVariant
from substantiate.evaluation.bootstrap import bootstrap_mean_ci
from substantiate.evaluation.dataset import Question
from substantiate.evaluation.judge import AnswerJudge, pinned_judge_client
from substantiate.evaluation.retrieval_bench import (
    CANDIDATES,
    SEED,
    VIDORE_ROOT,
    VIDORE_SUBSET,
    CachedScorer,
    variants,
)
from substantiate.evaluation.runner import VariantAnswer, run_variant, sample_questions
from substantiate.evaluation.verified_rag_bench import (
    DEFAULT_CHEAP_MODEL,
    GENERATOR_MODEL,
    knowledge_base,
)
from substantiate.ingestion.vidore_corpus import read_documents, source_for
from substantiate.llm.client import StructuredClient
from substantiate.llm.litellm_completer import LiteLLMCompleter
from substantiate.llm.retry import RetryingCompleter
from substantiate.llm.tiers import load_tier_models
from substantiate.llm.types import Tier
from substantiate.orchestration.state import SourceFacts
from substantiate.retrieval.dense import DenseRetriever
from substantiate.retrieval.keyword import Bm25Retriever
from substantiate.retrieval.rerank import CrossEncoderScorer, ScoringReranker
from substantiate.settings import Settings
from substantiate.storage.engine import make_engine
from substantiate.storage.orm import EvidenceRow, SourceRow
from substantiate.verification.answer import STATEMENTS

DEV_SIZE = 10
K = 5
OUT_DIR = Path("data/runs/agents-dev")
SUMMARY_FILE = "agents-dev.summary.json"
# Answers are composed from claims, not by a model. The judge only needs a provider
# that differs from the judge's, so this label stands in for a generator model.
COMPOSER = "substantiate/claims"
ANSWER_SHARE = Decimal("0.70")
TODAY = date.today
MAX_SECONDS = 4 * 3600.0


def split_budget(cap: Decimal) -> tuple[Decimal, Decimal]:
    """(cap per variant for answering, cap per variant for grading). Four variants."""
    answer = (cap * ANSWER_SHARE / 4).quantize(Decimal("0.0001"))
    grade = (cap * (1 - ANSWER_SHARE) / 4).quantize(Decimal("0.0001"))
    return answer, grade


def status_of(answer_text: str) -> str:
    """The answer status named by the statement the answer starts with."""
    for status, statement in STATEMENTS.items():
        if answer_text.startswith(statement):
            return status.value
    return "unknown"


class TimedVariant:
    """Wraps a variant and records the wall time of each answer, in seconds."""

    def __init__(self, inner: Any) -> None:
        self._inner = inner
        self.name: str = inner.name
        self.seconds: dict[str, float] = {}

    def answer(self, question: Question, *, budget: Budget) -> VariantAnswer:
        started = time.perf_counter()
        result = self._inner.answer(question, budget=budget)
        self.seconds[question.id] = time.perf_counter() - started
        return result


@dataclass(frozen=True)
class KnowledgeRow:
    evidence: Evidence
    facts: SourceFacts


def table_loader(
    table: dict[UUID, KnowledgeRow],
) -> Callable[[Sequence[UUID]], dict[UUID, tuple[Evidence, SourceFacts]]]:
    def load(ids: Sequence[UUID]) -> dict[UUID, tuple[Evidence, SourceFacts]]:
        return {
            eid: (table[eid].evidence, table[eid].facts) for eid in ids if eid in table
        }

    return load


def summarise(
    *,
    name: str,
    questions: Sequence[Question],
    answers_path: Path,
    verdicts_path: Path,
    seconds: dict[str, float],
    seed: int,
) -> dict[str, Any]:
    answers = _read_lines(answers_path)
    verdicts = {row["question_id"]: row for row in _read_lines(verdicts_path)}
    values = [
        1.0 if verdicts[q.id]["label"] == "correct" else 0.0
        for q in questions
        if q.id in verdicts
    ]
    interval = bootstrap_mean_ci(values, seed=seed) if values else None
    statuses: dict[str, int] = {}
    for row in answers:
        key = status_of(row["answer"])
        statuses[key] = statuses.get(key, 0) + 1
    answer_cost = sum(Decimal(row["cost_usd"]) for row in answers)
    grade_cost = sum(Decimal(row["cost_usd"]) for row in verdicts.values())
    return {
        "variant": name,
        "answered": len(answers),
        "graded": len(values),
        "accuracy": interval.mean if interval else None,
        "accuracy_ci": [interval.low, interval.high] if interval else None,
        "statuses": statuses,
        "answer_cost_usd": str(answer_cost),
        "grade_cost_usd": str(grade_cost),
        "mean_seconds": (sum(seconds.values()) / len(seconds)) if seconds else None,
    }


def _limits(cap: Decimal) -> Limits:
    return Limits(
        max_tokens=50_000_000,
        max_cost_usd=cap,
        max_calls=5_000,
        max_seconds=MAX_SECONDS,
    )


def _load_table(
    session: Session, doc_for_origin: dict[str, str]
) -> dict[UUID, KnowledgeRow]:
    rows = session.execute(
        select(
            EvidenceRow.id,
            EvidenceRow.source_id,
            EvidenceRow.content,
            EvidenceRow.modality,
            EvidenceRow.extraction_method,
            EvidenceRow.content_hash,
            SourceRow.origin,
            SourceRow.source_type,
            SourceRow.published_on,
        ).join(SourceRow, SourceRow.id == EvidenceRow.source_id)
    ).all()
    return {
        row.id: KnowledgeRow(
            evidence=Evidence(
                id=row.id,
                source_id=row.source_id,
                content=row.content,
                modality=Modality(row.modality),
                extraction_method=row.extraction_method,
                content_hash=row.content_hash,
            ),
            facts=SourceFacts(
                origin=row.origin,
                source_type=SourceType(row.source_type),
                modality=Modality(row.modality),
                published_on=row.published_on,
            ),
        )
        for row in rows
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="B3 to B6 dev run.")
    parser.add_argument("--cap-usd", type=Decimal, required=True)
    parser.add_argument("--size", type=int, default=DEV_SIZE)
    parser.add_argument("--seed", type=int, default=SEED)
    parser.add_argument("--cheap-model", default=DEFAULT_CHEAP_MODEL)
    parser.add_argument("--out-dir", type=Path, default=OUT_DIR)
    args = parser.parse_args(argv)

    from substantiate.ingestion.embedding import SentenceTransformerEmbedder

    questions = sample_questions(
        list(vidore.load(VIDORE_ROOT, subset=VIDORE_SUBSET)), args.size, args.seed
    )
    infos = read_documents(VIDORE_ROOT / "documents_metadata")
    doc_for_origin = {source_for(info).origin: doc_id for doc_id, info in infos.items()}

    completer = RetryingCompleter(LiteLLMCompleter())
    models = {**load_tier_models(), Tier.CHEAP: (args.cheap_model,)}
    client = StructuredClient(
        completer=completer, models=models, max_output_tokens=2048
    )
    answer_cap, grade_cap = split_budget(args.cap_usd)
    engine = make_engine(Settings().database_url)
    args.out_dir.mkdir(parents=True, exist_ok=True)

    with Session(engine) as session:
        kb, _key_of = knowledge_base(session, doc_for_origin)
        dense = DenseRetriever(session, SentenceTransformerEmbedder())
        reranker = ScoringReranker(CachedScorer(CrossEncoderScorer()))
        hybrid = variants(Bm25Retriever(kb), dense, reranker)["B2 full"]
        table = _load_table(session, doc_for_origin)
        loader = table_loader(table)

        def workers() -> dict[str, Worker]:
            return {
                name: RetrieverWorker(name, hybrid, k=K)
                for name in ("web", "scholarly", "multimodal")
            }

        built: list[tuple[str, Any, str]] = [
            ("B3", VerifiedRagVariant(client, hybrid), GENERATOR_MODEL),
            (
                "B4",
                single_agent_variant(
                    client=client,
                    agent=RetrieverWorker("web", hybrid, k=K),
                    load=loader,
                    today=TODAY,
                ),
                COMPOSER,
            ),
            (
                "B5",
                orchestrator_variant(
                    client=client, workers=workers(), load=loader, today=TODAY
                ),
                COMPOSER,
            ),
            (
                "B6",
                contradiction_variant(
                    client=client, workers=workers(), load=loader, today=TODAY
                ),
                COMPOSER,
            ),
        ]
        summaries: list[dict[str, Any]] = []
        for name, variant, generator in built:
            timed = TimedVariant(variant)
            judge = AnswerJudge(
                client=pinned_judge_client(completer), generator_model=generator
            )
            answers_path = args.out_dir / f"{name.lower()}.answers.jsonl"
            verdicts_path = args.out_dir / f"{name.lower()}.verdicts.jsonl"
            run = run_variant(
                timed,
                questions,
                output=answers_path,
                budget=Budget(limits=_limits(answer_cap)),
                seed=args.seed,
            )
            answers = {
                str(row["question_id"]): str(row["answer"])
                for row in _read_lines(answers_path)
            }
            _, grade_stop = _grade(
                questions,
                answers,
                judge,
                Budget(limits=_limits(grade_cap)),
                verdicts_path,
            )
            summary = summarise(
                name=name,
                questions=questions,
                answers_path=answers_path,
                verdicts_path=verdicts_path,
                seconds=timed.seconds,
                seed=args.seed,
            )
            summary["stopped"] = [
                reason for reason in (run.stopped_reason, grade_stop) if reason
            ]
            summaries.append(summary)
            print(json.dumps(summary, sort_keys=True), flush=True)
    engine.dispose()

    report = {
        "dataset": f"vidore-v3:{VIDORE_SUBSET}",
        "size": len(questions),
        "seed": args.seed,
        "cap_usd": str(args.cap_usd),
        "per_variant_answer_cap_usd": str(answer_cap),
        "per_variant_grade_cap_usd": str(grade_cap),
        "candidates": CANDIDATES,
        "k": K,
        "iteration_limit": ITERATION_LIMIT,
        "verifier_model": args.cheap_model,
        "judge_model": "openai/gpt-6-luna",
        "variants": summaries,
    }
    (args.out_dir / SUMMARY_FILE).write_text(
        json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
