from decimal import Decimal
from uuid import NAMESPACE_URL, UUID, uuid4, uuid5

import pytest

from substantiate.agents.interfaces import WorkerRun, WorkerTask
from substantiate.agents.knowledge_base import KnowledgeFirstWorker
from substantiate.domain.budget import Budget, Limits, Usage
from substantiate.domain.investigation import EvidenceBundle
from substantiate.retrieval.filters import Filters
from substantiate.retrieval.interfaces import Hit

QUERY = "does tool X support JSON mode"


def _budget() -> Budget:
    return Budget(
        limits=Limits(
            max_tokens=10_000,
            max_cost_usd=Decimal("10"),
            max_calls=100,
            max_seconds=1000.0,
        )
    )


def _id(label: str) -> UUID:
    return uuid5(NAMESPACE_URL, f"test-kb/{label}")


class FixedRetriever:
    name = "fixed"

    def __init__(self, hits: list[Hit]) -> None:
        self._hits = hits
        self.calls = 0

    def retrieve(self, query: str, filters: Filters, k: int) -> list[Hit]:
        self.calls += 1
        return self._hits[:k]


class ScriptedJudge:
    """Says yes for the passages in `supporting`. Charges one call per check."""

    def __init__(self, supporting: set[str]) -> None:
        self._supporting = supporting
        self.checked: list[str] = []

    def supports(self, claim: str, hit: Hit, budget: Budget) -> tuple[bool, Budget]:
        self.checked.append(hit.content)
        ok = hit.content in self._supporting
        return ok, budget.charge(Usage(calls=1, cost_usd=Decimal("0.001")))


class LiveWorker:
    name = "web"

    def __init__(self) -> None:
        self.calls = 0

    def run(self, task: WorkerTask, *, budget: Budget) -> WorkerRun:
        self.calls += 1
        bundle = EvidenceBundle(
            investigation_id=task.investigation_id,
            worker=self.name,
            evidence_ids=(_id("live"),),
            rationale="live result",
        )
        return WorkerRun(bundle=bundle, budget=budget)


def _hits(*texts: str) -> list[Hit]:
    return [
        Hit(evidence_id=_id(text), content=text, score=1.0 / (i + 1))
        for i, text in enumerate(texts)
    ]


def _task() -> WorkerTask:
    return WorkerTask(investigation_id=uuid4(), claim_id=None, query=QUERY)


def test_matching_stored_evidence_skips_the_live_worker() -> None:
    live = LiveWorker()
    worker = KnowledgeFirstWorker(
        retriever=FixedRetriever(_hits("stored yes", "stored no")),
        judge=ScriptedJudge({"stored yes"}),
        live=live,
    )
    run = worker.run(_task(), budget=_budget())

    assert live.calls == 0
    assert run.bundle.worker == "knowledge-base"
    assert run.bundle.evidence_ids == (_id("stored yes"),)


def test_match_judges_every_candidate_so_a_later_supporting_passage_is_kept() -> None:
    # Retrieval ranks two blog passages first. Stopping at the first match would
    # drop a later stored passage (a primary source) before verification sees it.
    live = LiveWorker()
    judge = ScriptedJudge({"a", "c"})
    worker = KnowledgeFirstWorker(
        retriever=FixedRetriever(_hits("a", "b", "c")),
        judge=judge,
        live=live,
    )
    run = worker.run(_task(), budget=_budget())

    assert judge.checked == ["a", "b", "c"]
    assert live.calls == 0
    assert run.bundle.evidence_ids == (_id("a"), _id("c"))


def test_no_verified_match_falls_through_to_the_live_worker() -> None:
    live = LiveWorker()
    worker = KnowledgeFirstWorker(
        retriever=FixedRetriever(_hits("near miss")),
        judge=ScriptedJudge(set()),
        live=live,
    )
    run = worker.run(_task(), budget=_budget())

    assert live.calls == 1
    # The stored candidate is pooled with the live results, so verification sees both.
    assert run.bundle.evidence_ids == (_id("near miss"), _id("live"))
    assert run.stored == (_id("near miss"),)


def test_retrieval_alone_is_not_a_match() -> None:
    # The top hit scores highest, but the judge rejects it: no shortcut.
    live = LiveWorker()
    judge = ScriptedJudge(set())
    worker = KnowledgeFirstWorker(
        retriever=FixedRetriever(_hits("top but wrong")),
        judge=judge,
        live=live,
    )
    worker.run(_task(), budget=_budget())

    assert judge.checked == ["top but wrong"]
    assert live.calls == 1


def test_need_two_requires_two_verified_passages() -> None:
    live = LiveWorker()
    worker = KnowledgeFirstWorker(
        retriever=FixedRetriever(_hits("one", "two")),
        judge=ScriptedJudge({"one"}),
        live=live,
        need=2,
    )
    run = worker.run(_task(), budget=_budget())

    assert live.calls == 1
    assert run.bundle.worker == "web"


def test_judge_calls_are_charged_on_both_paths() -> None:
    worker = KnowledgeFirstWorker(
        retriever=FixedRetriever(_hits("a", "b")),
        judge=ScriptedJudge({"b"}),
        live=LiveWorker(),
    )
    run = worker.run(_task(), budget=_budget())

    # Two judge calls ran before the match; the live worker added none here.
    assert run.budget.spent.calls == 2
    assert run.bundle.evidence_ids == (_id("b"),)


def test_empty_knowledge_base_goes_live() -> None:
    live = LiveWorker()
    worker = KnowledgeFirstWorker(
        retriever=FixedRetriever([]), judge=ScriptedJudge(set()), live=live
    )
    worker.run(_task(), budget=_budget())
    assert live.calls == 1


@pytest.mark.parametrize(("need", "k"), [(0, 5), (3, 2)])
def test_invalid_need_or_k_is_refused(need: int, k: int) -> None:
    with pytest.raises(ValueError):
        KnowledgeFirstWorker(
            retriever=FixedRetriever([]),
            judge=ScriptedJudge(set()),
            live=LiveWorker(),
            need=need,
            k=k,
        )
