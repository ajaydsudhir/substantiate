"""Step 257: the evidence-first pipeline and closed-book B0 on the verified gap set.

The knowledge base is the 18 snapshot abstracts in `data/raw/gapset/snapshots`, indexed
with BM25 only (no dense model, no reranker, no web search). Every question sees the
whole knowledge base, not only its own gold sources. Review is off, so every number is
automatic. Answers from the pipeline are scored by its own citation check, never by a
model judge; B0 has no citations, so citation metrics are not defined for it.

Resumable and capped through `full_run.run_full`, which keeps one output file per
variant and counts the spend of every file in the folder. Run it with a pilot first:

    uv run python -m substantiate.evaluation.evidence_first --pilot 10 --cap-usd 0.10
    uv run python -m substantiate.evaluation.evidence_first --cap-usd 1.00
    uv run python -m substantiate.evaluation.evidence_first \
        --dataset scifact --cap-usd 0.30
    uv run python -m substantiate.evaluation.evidence_first --no-freshness \
        --out data/runs/evidence-first-nofresh --cap-usd 0.20

Pipeline details are written to `evidence-first.details.jsonl` next to the answers.
"""

import argparse
import itertools
import json
import re
import time
from collections import Counter
from collections.abc import Sequence
from contextlib import nullcontext
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any
from unittest import mock
from uuid import NAMESPACE_URL, uuid5

import pyarrow.parquet as pq

from substantiate.agents.interfaces import Worker, WorkerRun, WorkerTask
from substantiate.agents.retriever_worker import RetrieverWorker
from substantiate.agents.scout import Scout
from substantiate.domain.budget import Budget
from substantiate.domain.claims import RelationshipType
from substantiate.domain.enums import Modality, SourceType, VerificationStatus
from substantiate.domain.evidence import Evidence, content_hash
from substantiate.domain.investigation import EvidenceBundle
from substantiate.evaluation import scifact
from substantiate.evaluation.agent_b4 import ITERATION_LIMIT, remaining_limits
from substantiate.evaluation.baselines import ClosedBookVariant
from substantiate.evaluation.bootstrap import bootstrap_mean_ci
from substantiate.evaluation.dataset import Question
from substantiate.evaluation.full_run import GAPSET_ITEMS, run_full
from substantiate.evaluation.gapset_adapter import GapSetAdapter
from substantiate.evaluation.hotpotqa import HotpotQAAdapter
from substantiate.evaluation.runner import VariantAnswer
from substantiate.llm.client import StructuredClient
from substantiate.llm.litellm_completer import LiteLLMCompleter
from substantiate.llm.retry import RetryingCompleter
from substantiate.llm.tiers import load_tier_models
from substantiate.llm.types import MalformedOutputError
from substantiate.orchestration import assess
from substantiate.orchestration.graph import build_graph
from substantiate.orchestration.run import InvestigationResult, Runner, runner
from substantiate.orchestration.state import SourceFacts
from substantiate.retrieval.keyword import Bm25Retriever, IndexedEvidence

SNAPSHOTS = Path("data/raw/gapset/snapshots")
MANIFEST = Path("data/gapset/snapshots.manifest.json")
OUT_DIR = Path("data/runs/evidence-first")
OUT_SCIFACT = Path("data/runs/evidence-first-scifact")
OUT_HOTPOT = Path("data/runs/evidence-first-hotpotqa")
HOTPOT_ROOT = Path("data/raw/hotpotqa")
HOTPOT_SIZE = 20
OUT_OF_DOMAIN = "out-of-domain"
SCIFACT_ROOT = Path("data/raw/scifact")
SCIFACT_SIZE = 20
DETAILS = "evidence-first.details.jsonl"
B0_DETAILS = "b0.details.jsonl"
ANSWER_DATE = date(2026, 12, 26)
K = 5
SEED = 1
ABSTENTION = {"insufficient", "none"}
NO_ANSWER = {"none", "error"}
_DATE = re.compile(r"(?:Submitted on |\[v1\][^\]]*?\w{3}, )(\d{1,2} \w{3} \d{4})")


@dataclass(frozen=True)
class CorpusItem:
    evidence: Evidence
    facts: SourceFacts
    indexed: IndexedEvidence


def abstract_of(raw: str) -> str:
    """The abstract paragraph of a landing-page snapshot, without page boilerplate."""
    start = raw.find("Abstract:")
    text = raw[start + len("Abstract:") :] if start >= 0 else raw
    cut = [i for i in (text.find("Comments:"), text.find("Subjects:")) if i > 0]
    text = text[: min(cut)] if cut else text[:3000]
    return re.sub(r"\s+", " ", text).strip()


def published_on(raw: str) -> date | None:
    match = _DATE.search(raw)
    return date.fromisoformat(_iso(match.group(1))) if match else None


def _iso(day: str) -> str:
    return datetime.strptime(day, "%d %b %Y").date().isoformat()


def build_corpus(
    manifest: Path = MANIFEST, snapshots: Path = SNAPSHOTS
) -> list[CorpusItem]:
    """One abstract per snapshot source. Refused sources have no snapshot."""
    items: list[CorpusItem] = []
    for row in json.loads(manifest.read_text(encoding="utf-8")):
        if row.get("status") != "snapshot":
            continue
        url = row["url"]
        raw = (snapshots / f"{row['sha256']}.txt").read_text(encoding="utf-8")
        text = abstract_of(raw)
        source_id = uuid5(NAMESPACE_URL, url)
        evidence = Evidence(
            id=uuid5(NAMESPACE_URL, f"{url}#abstract"),
            source_id=source_id,
            content=text,
            modality=Modality.TEXT,
            extraction_method="gapset-snapshot-abstract",
            content_hash=content_hash(text),
        )
        date_ = published_on(raw)
        facts = SourceFacts(
            origin=url,
            source_type=SourceType.PREPRINT,
            modality=Modality.TEXT,
            published_on=date_,
        )
        indexed = IndexedEvidence(
            evidence_id=evidence.id,
            content=text,
            source_type=SourceType.PREPRINT,
            published_on=date_,
            modality=Modality.TEXT,
        )
        items.append(CorpusItem(evidence, facts, indexed))
    return items


def build_corpus_scifact(root: Path = SCIFACT_ROOT) -> list[CorpusItem]:
    """One item per SciFact document (title and abstract). The corpus has no dates, so
    the freshness rule does not apply to these sources."""
    items: list[CorpusItem] = []
    for line in (root / "corpus.jsonl").read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        doc = json.loads(line)
        text = re.sub(
            r"\s+", " ", f"{doc['title']} {' '.join(doc['abstract'])}"
        ).strip()
        origin = f"scifact:{doc['doc_id']}"
        evidence = Evidence(
            id=uuid5(NAMESPACE_URL, f"{origin}#abstract"),
            source_id=uuid5(NAMESPACE_URL, origin),
            content=text,
            modality=Modality.TEXT,
            extraction_method="scifact-corpus",
            content_hash=content_hash(text),
        )
        facts = SourceFacts(
            origin=origin,
            source_type=SourceType.PEER_REVIEWED_PAPER,
            modality=Modality.TEXT,
            published_on=None,
        )
        indexed = IndexedEvidence(
            evidence_id=evidence.id,
            content=text,
            source_type=SourceType.PEER_REVIEWED_PAPER,
            published_on=None,
            modality=Modality.TEXT,
        )
        items.append(CorpusItem(evidence, facts, indexed))
    return items


def hotpotqa_gold(root: Path = HOTPOT_ROOT, size: int = HOTPOT_SIZE) -> list[Question]:
    """The first `size` validation questions with resolvable gold facts. Out of domain:
    general Wikipedia questions. Fixed order, so the subset is reproducible."""
    return list(itertools.islice(HotpotQAAdapter(root).load("validation"), size))


def build_corpus_hotpotqa(
    questions: Sequence[Question], root: Path = HOTPOT_ROOT
) -> list[CorpusItem]:
    """Every context paragraph of the given questions (gold and distractors), one item
    per distinct paragraph. Wikipedia articles, undated. The paragraphs form the
    knowledge base, so retrieval must find the gold paragraph among the distractors."""
    wanted = {q.id for q in questions}
    seen: set[tuple[str, str]] = set()
    items: list[CorpusItem] = []
    for path in sorted((root / "distractor" / "validation").glob("*.parquet")):
        for row in pq.read_table(path).to_pylist():
            if str(row["id"]) not in wanted:
                continue
            paragraphs = zip(
                row["context"]["title"], row["context"]["sentences"], strict=True
            )
            for title, sentences in paragraphs:
                text = re.sub(r"\s+", " ", f"{title}. {' '.join(sentences)}").strip()
                if (title, text) in seen:
                    continue
                seen.add((title, text))
                origin = f"hotpotqa:{title}"
                evidence = Evidence(
                    id=uuid5(NAMESPACE_URL, f"{origin}#{content_hash(text)}"),
                    source_id=uuid5(NAMESPACE_URL, origin),
                    content=text,
                    modality=Modality.TEXT,
                    extraction_method="hotpotqa-context",
                    content_hash=content_hash(text),
                )
                facts = SourceFacts(
                    origin=origin,
                    source_type=SourceType.WIKI_ARTICLE,
                    modality=Modality.TEXT,
                    published_on=None,
                )
                indexed = IndexedEvidence(
                    evidence_id=evidence.id,
                    content=text,
                    source_type=SourceType.WIKI_ARTICLE,
                    published_on=None,
                    modality=Modality.TEXT,
                )
                items.append(CorpusItem(evidence, facts, indexed))
    return items


_ARTICLES = frozenset({"a", "an", "the"})


def _tokens(text: str) -> list[str]:
    words = re.sub(r"[^\w\s]", " ", text.lower()).split()
    return [t for t in words if t not in _ARTICLES]


def token_f1(prediction: str, gold: str) -> float:
    """SQuAD-style token overlap F1 after lowercasing, punctuation and article removal.
    A coarse measure: a long correct sentence scores low against a short gold span."""
    pred, ref = Counter(_tokens(prediction)), Counter(_tokens(gold))
    common = sum((pred & ref).values())
    if common == 0:
        return 0.0
    precision = common / sum(pred.values())
    recall = common / sum(ref.values())
    return 2 * precision * recall / (precision + recall)


def scifact_gold(root: Path = SCIFACT_ROOT, size: int = SCIFACT_SIZE) -> list[Question]:
    """The first `size` dev claims that have rationale. Fixed order, so the subset is
    reproducible. SciFact has no gold answer or status: the claims are only inputs."""
    return list(itertools.islice(scifact.questions(root, split="dev"), size))


class NoVisualWorker:
    """The gap set has no page images, so the multimodal worker returns nothing."""

    name = "multimodal"

    def run(self, task: WorkerTask, *, budget: Budget) -> WorkerRun:
        bundle = EvidenceBundle(
            investigation_id=task.investigation_id,
            worker=self.name,
            evidence_ids=(),
            rationale="no visual sources in the gap set",
        )
        return WorkerRun(bundle=bundle, budget=budget)


def pipeline_runner(corpus: Sequence[CorpusItem], client: StructuredClient) -> Runner:
    table = {item.evidence.id: (item.evidence, item.facts) for item in corpus}
    retriever = Bm25Retriever([item.indexed for item in corpus])
    workers: dict[str, Worker] = {
        "scout": Scout(
            {
                "web": RetrieverWorker("web", retriever, k=K),
                "scholarly": RetrieverWorker("scholarly", retriever, k=K),
            }
        ),
        "multimodal": NoVisualWorker(),
    }
    graph = build_graph(
        client=client,
        workers=workers,
        load=lambda ids: {eid: table[eid] for eid in ids if eid in table},
        today=lambda: ANSWER_DATE,
        investigate_contradictions=False,
    )
    return runner(graph, iteration_limit=ITERATION_LIMIT)


def _append(path: Path, record: dict[str, Any]) -> None:
    with path.open("a", encoding="utf-8") as sink:
        sink.write(json.dumps(record, sort_keys=True) + "\n")


class EvidenceFirstVariant:
    name = "evidence-first"

    def __init__(self, run: Runner, details: Path) -> None:
        self._run = run
        self._details = details

    def answer(self, question: Question, *, budget: Budget) -> VariantAnswer:
        started = time.perf_counter()
        try:
            result: InvestigationResult = self._run(
                question.text, remaining_limits(budget)
            )
        except MalformedOutputError as error:
            # One bad model reply must not end the run: record an error, not an answer.
            _append(
                self._details,
                _error_record(question, time.perf_counter() - started, error),
            )
            return VariantAnswer(text="", budget=budget, generator=None)
        seconds = time.perf_counter() - started
        _append(self._details, _pipeline_record(question, result, seconds))
        return VariantAnswer(
            text=result.answer,
            budget=budget.charge(result.spent),
            generator=result.generator_model,
        )


def _error_record(
    question: Question, seconds: float, error: Exception
) -> dict[str, Any]:
    return {
        "question_id": question.id,
        "gold_status": question.metadata.get("answer_status"),
        "status": "error",
        "answer_claims": [],
        "sentences": None,
        "drafted": False,
        "confidence": None,
        "citations_ok": None,
        "seconds": round(seconds, 3),
        "error": str(error)[:200],
    }


def _pipeline_record(
    question: Question, result: InvestigationResult, seconds: float
) -> dict[str, Any]:
    supported = {
        rel.claim_id
        for rel in result.relationships
        if rel.verification_status is VerificationStatus.SUPPORTED
        and rel.relationship_type is RelationshipType.SUPPORTS
    }
    answer_step = [e for e in result.trace if e.stage == "answer"]
    decision = answer_step[-1].decision if answer_step else {}
    return {
        "question_id": question.id,
        "gold_status": question.metadata.get("answer_status"),
        "status": result.answer_status.value,
        "answer_claims": [
            {"claim_id": str(cid), "supported": cid in supported}
            for cid in result.answer_claim_ids
        ],
        "sentences": decision.get("sentences"),
        "drafted": decision.get("drafted"),
        "confidence": result.answer_confidence,
        "citations_ok": decision.get("citations_ok"),
        "seconds": round(seconds, 3),
    }


class TimedClosedBook:
    """B0 with a latency record. Answers are not checked: B0 has no citations."""

    name = "B0"

    def __init__(self, inner: ClosedBookVariant, details: Path) -> None:
        self._inner = inner
        self._details = details

    def answer(self, question: Question, *, budget: Budget) -> VariantAnswer:
        started = time.perf_counter()
        try:
            result = self._inner.answer(question, budget=budget)
        except MalformedOutputError as error:
            _append(
                self._details,
                {
                    "question_id": question.id,
                    "gold_status": question.metadata.get("answer_status"),
                    "empty": True,
                    "seconds": round(time.perf_counter() - started, 3),
                    "error": str(error)[:200],
                },
            )
            return VariantAnswer(text="", budget=budget, generator=None)
        seconds = time.perf_counter() - started
        _append(
            self._details,
            {
                "question_id": question.id,
                "gold_status": question.metadata.get("answer_status"),
                "empty": not result.text.strip(),
                "seconds": round(seconds, 3),
            },
        )
        return result


def _rows(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def _mean(values: Sequence[float]) -> float | None:
    return sum(values) / len(values) if values else None


def _group(question: Question) -> str:
    """The gold status, or "all" for a dataset without one (SciFact)."""
    return str(question.metadata.get("answer_status", "all"))


def summarise(
    out_dir: Path,
    gold: Sequence[Question],
    dataset: str,
    *,
    score_answers: bool = False,
) -> dict[str, Any]:
    """Per group (gold status, or "all"): the pipeline's and B0's measures, and a
    bootstrap interval on status agreement. Agreement counts only questions with a
    gold status. With `score_answers`, token F1 against the gold answer (with interval)
    is added per variant."""
    pipeline = {r["question_id"]: r for r in _rows(out_dir / DETAILS)}
    b0 = {r["question_id"]: r for r in _rows(out_dir / B0_DETAILS)}
    answers_ef = {
        r["question_id"]: r for r in _rows(out_dir / f"{dataset}.evidence-first.jsonl")
    }
    answers_b0 = {r["question_id"]: r for r in _rows(out_dir / f"{dataset}.B0.jsonl")}
    statuses = sorted({_group(q) for q in gold})
    per_status: dict[str, Any] = {}
    agreement: list[float] = []
    for status in statuses:
        ids = [q.id for q in gold if _group(q) == status and q.id in pipeline]
        recs = [pipeline[i] for i in ids]
        scored = [r for r in recs if r["gold_status"] is not None]
        claims = [c for r in recs for c in r["answer_claims"]]
        n = len(recs)
        ef_costs = [Decimal(answers_ef[i]["cost_usd"]) for i in ids if i in answers_ef]
        b0_ids = [q.id for q in gold if _group(q) == status and q.id in b0]
        b0_costs = [
            Decimal(answers_b0[i]["cost_usd"]) for i in b0_ids if i in answers_b0
        ]
        for r in recs:
            if r["gold_status"] is not None:
                agreement.append(1.0 if r["status"] == r["gold_status"] else 0.0)
        per_status[status] = {
            "n": n,
            "evidence_first": {
                "status_agreement": _share(
                    [r["status"] == r["gold_status"] for r in scored]
                )
                if scored
                else None,
                "answer_rate": _share([r["status"] not in NO_ANSWER for r in recs]),
                "abstention_rate": _share([r["status"] in ABSTENTION for r in recs]),
                "citation_pass_share": _share([c["supported"] for c in claims])
                if claims
                else None,
                "unsupported_sentence_rate": (
                    _share([not c["supported"] for c in claims]) if claims else None
                ),
                "answer_sentences": len(claims),
                "drafted_share": _share([bool(r["drafted"]) for r in recs]),
                "mean_cost_usd": str(sum(ef_costs) / len(ef_costs))
                if ef_costs
                else None,
                "mean_seconds": _mean([r["seconds"] for r in recs]),
            },
            "b0": {
                "n": len(b0_ids),
                "answer_rate": _share([not b0[i]["empty"] for i in b0_ids])
                if b0_ids
                else None,
                "mean_cost_usd": str(sum(b0_costs) / len(b0_costs))
                if b0_costs
                else None,
                "mean_seconds": _mean([b0[i]["seconds"] for i in b0_ids]),
                "citation_and_abstention": "not defined: no citations, no abstention",
            },
        }
    if score_answers:
        _add_answer_scores(per_status, out_dir, gold, dataset)
    interval = bootstrap_mean_ci(agreement, seed=SEED) if agreement else None
    return {
        "per_gold_status": per_status,
        "status_agreement_ci": (
            [interval.mean, interval.low, interval.high] if interval else None
        ),
        "questions_scored": len(agreement),
    }


def _add_answer_scores(
    per_status: dict[str, Any],
    out_dir: Path,
    gold: Sequence[Question],
    dataset: str,
) -> None:
    answers = {
        "evidence_first": {
            r["question_id"]: r["answer"]
            for r in _rows(out_dir / f"{dataset}.evidence-first.jsonl")
        },
        "b0": {
            r["question_id"]: r["answer"]
            for r in _rows(out_dir / f"{dataset}.B0.jsonl")
        },
    }
    for group, measures in per_status.items():
        for name, by_id in answers.items():
            values = [
                token_f1(by_id[q.id], q.gold_answer or "")
                for q in gold
                if _group(q) == group and q.id in by_id
            ]
            interval = bootstrap_mean_ci(values, seed=SEED) if values else None
            measures[name]["answer_f1"] = {
                "n": len(values),
                "mean": interval.mean if interval else None,
                "ci": [interval.low, interval.high] if interval else None,
            }


def _share(flags: Sequence[bool]) -> float | None:
    return sum(1 for f in flags if f) / len(flags) if flags else None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Step 257: evidence-first vs B0 on the gap set."
    )
    parser.add_argument(
        "--dataset", choices=["gapset", "scifact", "hotpotqa"], default="gapset"
    )
    parser.add_argument("--pilot", type=int, default=None, help="first N items only")
    parser.add_argument("--cap-usd", type=Decimal, required=True)
    parser.add_argument("--out", type=Path, default=None)
    parser.add_argument(
        "--no-freshness",
        action="store_true",
        help="sensitivity run: disable the 730-day evidence-age rule",
    )
    args = parser.parse_args(argv)

    if args.dataset == "gapset":
        gold = list(GapSetAdapter(GAPSET_ITEMS).load("verified"))
        corpus = build_corpus()
        out = args.out or OUT_DIR
    elif args.dataset == "scifact":
        gold = scifact_gold()
        corpus = build_corpus_scifact()
        out = args.out or OUT_SCIFACT
    else:
        # The corpus is built from all 20 questions, also in a pilot, so every run
        # searches the same knowledge base.
        gold = hotpotqa_gold()
        corpus = build_corpus_hotpotqa(gold)
        out = args.out or OUT_HOTPOT
    if args.pilot is not None:
        gold = gold[: args.pilot]
    print(f"knowledge base: {len(corpus)} sources; questions: {len(gold)}")

    client = StructuredClient(
        completer=RetryingCompleter(LiteLLMCompleter()),
        models=load_tier_models(),
        max_output_tokens=2048,
    )
    out.mkdir(parents=True, exist_ok=True)
    details = out / DETAILS
    variants = {
        "evidence-first": EvidenceFirstVariant(
            pipeline_runner(corpus, client), details
        ),
        "B0": TimedClosedBook(ClosedBookVariant(client), out / B0_DETAILS),
    }
    # The freshness rule is patched only for this run; the constant is restored after.
    freshness = (
        mock.patch.object(assess, "MAX_EVIDENCE_AGE_DAYS", None)
        if args.no_freshness
        else nullcontext()
    )
    with freshness:
        results = run_full(
            questions={args.dataset: gold},
            variants=variants,
            out_dir=out,
            cap_usd=args.cap_usd,
            seed=SEED,
        )
    for result in results:
        print(
            f"{result.dataset} {result.variant}: answered {result.answered}, "
            f"skipped {result.skipped}, spent ${result.spent_usd}, "
            f"stopped {result.stopped or 'no'}"
        )
    summary = summarise(
        out, gold, args.dataset, score_answers=args.dataset == "hotpotqa"
    )
    if args.dataset == "hotpotqa":
        summary["domain"] = OUT_OF_DOMAIN
    summary["dataset"] = args.dataset
    summary["evidence_age_rule_days"] = (
        None if args.no_freshness else assess.MAX_EVIDENCE_AGE_DAYS
    )
    (out / "evidence-first.summary.json").write_text(
        json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    print(json.dumps(summary["questions_scored"]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
