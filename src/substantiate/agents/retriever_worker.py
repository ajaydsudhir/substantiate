"""Worker that searches a retriever over an index already held locally.

No network call is made, so the worker spends no provider cost. It charges one call
to its share so the call limit still bounds how many searches a run can do. Used by
the evaluation dev run, where every worker searches the same local index.
"""

from substantiate.agents.interfaces import WorkerRun, WorkerTask
from substantiate.domain.budget import Budget, Usage
from substantiate.domain.investigation import EvidenceBundle
from substantiate.retrieval.filters import Filters
from substantiate.retrieval.interfaces import Retriever


class RetrieverWorker:
    def __init__(self, name: str, retriever: Retriever, *, k: int = 5) -> None:
        if k < 1:
            raise ValueError("k must be at least 1")
        self.name = name
        self._retriever = retriever
        self._k = k

    def run(self, task: WorkerTask, *, budget: Budget) -> WorkerRun:
        budget = budget.reserve(Usage(calls=1))
        hits = self._retriever.retrieve(task.query, Filters(), self._k)
        evidence_ids = tuple(dict.fromkeys(hit.evidence_id for hit in hits))
        bundle = EvidenceBundle(
            investigation_id=task.investigation_id,
            worker=self.name,
            evidence_ids=evidence_ids,
            rationale=f"top {len(evidence_ids)} passages from {self._retriever.name}",
        )
        return WorkerRun(bundle=bundle, budget=budget)
