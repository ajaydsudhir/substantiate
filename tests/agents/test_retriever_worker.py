from decimal import Decimal
from uuid import uuid4

import pytest

from substantiate.agents.interfaces import WorkerTask
from substantiate.agents.retriever_worker import RetrieverWorker
from substantiate.domain.budget import Budget, BudgetExceeded, Limits, Usage
from substantiate.retrieval.filters import Filters
from substantiate.retrieval.interfaces import Hit


class FakeRetriever:
    name = "fake-index"

    def __init__(self, hits: list[Hit]) -> None:
        self._hits = hits
        self.calls: list[tuple[str, int]] = []

    def retrieve(self, query: str, filters: Filters, k: int) -> list[Hit]:
        assert filters == Filters()
        self.calls.append((query, k))
        return self._hits[:k]


def _budget(calls: int = 5) -> Budget:
    return Budget(
        limits=Limits(
            max_tokens=1000,
            max_cost_usd=Decimal("1"),
            max_calls=calls,
            max_seconds=60.0,
        )
    )


def _task() -> WorkerTask:
    return WorkerTask(investigation_id=uuid4(), claim_id=uuid4(), query="JSON mode?")


def test_worker_returns_the_hit_ids_once_each_and_charges_one_call() -> None:
    first, second = uuid4(), uuid4()
    retriever = FakeRetriever(
        [Hit(first, "a", 0.9), Hit(second, "b", 0.5), Hit(first, "a again", 0.4)]
    )
    worker = RetrieverWorker("web", retriever, k=3)

    run = worker.run(_task(), budget=_budget())

    assert run.bundle.evidence_ids == (first, second)
    assert run.bundle.worker == "web"
    assert run.budget.spent.calls == 1
    assert retriever.calls == [("JSON mode?", 3)]


def test_worker_stops_when_its_call_share_is_used_up() -> None:
    worker = RetrieverWorker("web", FakeRetriever([]), k=2)
    spent_out = _budget(calls=1).charge(Usage(calls=1))

    with pytest.raises(BudgetExceeded):
        worker.run(_task(), budget=spent_out)


def test_k_must_be_at_least_one() -> None:
    with pytest.raises(ValueError):
        RetrieverWorker("web", FakeRetriever([]), k=0)
