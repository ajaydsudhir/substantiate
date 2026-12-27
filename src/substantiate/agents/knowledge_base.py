"""Knowledge-base-first lookup: stored evidence is checked before any live search.

Retrieval scores are not trusted to mean support. Each retrieved passage goes
through a judge (the verifier in the composition root), and a claim matches when
at least `need` passages are judged supporting. On a match the live worker is not
called. Otherwise the live worker runs as usual and its result is returned.
The judge's calls are charged to the budget either way.
"""

from typing import Protocol

from substantiate.agents.interfaces import Worker, WorkerRun, WorkerTask
from substantiate.domain.budget import Budget
from substantiate.domain.investigation import EvidenceBundle
from substantiate.retrieval.filters import Filters
from substantiate.retrieval.interfaces import Hit, Retriever


class Judge(Protocol):
    def supports(self, claim: str, hit: Hit, budget: Budget) -> tuple[bool, Budget]: ...


class KnowledgeFirstWorker:
    name = "knowledge-base"

    def __init__(
        self,
        *,
        retriever: Retriever,
        judge: Judge,
        live: Worker,
        need: int = 1,
        k: int = 5,
    ) -> None:
        if need < 1:
            raise ValueError("need must be at least 1")
        if k < need:
            raise ValueError("k must be at least need")
        self._retriever = retriever
        self._judge = judge
        self._live = live
        self._need = need
        self._k = k

    def run(self, task: WorkerTask, *, budget: Budget) -> WorkerRun:
        supporting: list[Hit] = []
        candidates = self._retriever.retrieve(task.query, Filters(), self._k)
        # Every candidate is judged, not only up to `need`: retrieval order is not
        # source quality, so stopping early drops later stored passages before the
        # verifier sees them. The cost is at most k cheap judge calls per claim.
        for hit in candidates:
            ok, budget = self._judge.supports(task.query, hit, budget)
            if ok:
                supporting.append(hit)

        if len(supporting) >= self._need:
            bundle = EvidenceBundle(
                investigation_id=task.investigation_id,
                worker=self.name,
                evidence_ids=tuple(hit.evidence_id for hit in supporting),
                rationale=f"{len(supporting)} stored passages verified; no live search",
            )
            return WorkerRun(bundle=bundle, budget=budget, stored=bundle.evidence_ids)

        # No match: the stored candidates are pooled with the live results, so the
        # verifier weighs both sources. The judge's verdicts only pick the candidates.
        live = self._live.run(task, budget=budget)
        stored_ids = tuple(hit.evidence_id for hit in candidates)
        bundle = EvidenceBundle(
            investigation_id=live.bundle.investigation_id,
            worker=live.bundle.worker,
            evidence_ids=tuple(dict.fromkeys(stored_ids + live.bundle.evidence_ids)),
            rationale=live.bundle.rationale,
        )
        return WorkerRun(
            bundle=bundle,
            budget=live.budget,
            gaps=live.gaps,
            findings=live.findings,
            stored=stored_ids,
        )
