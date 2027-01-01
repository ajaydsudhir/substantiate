"""Scout: the one search agent. It finds candidate sources for a claim.

Its routes run in order (stored knowledge then web search, then scholarly search).
Each route gets an equal share of the Scout's budget, and the results are merged into
one bundle. A failing route becomes a gap; the other routes still run.

The Scout never reads a source in full (the Reader does), never judges support (the
Verifier does) and never writes a claim. This module imports no reader or verifier.
"""

import time
from collections.abc import Iterable, Mapping
from decimal import Decimal
from uuid import UUID

import structlog

from substantiate.agents.interfaces import Finding, Worker, WorkerRun, WorkerTask
from substantiate.domain.budget import Budget, BudgetExceeded, Limits, Usage
from substantiate.domain.investigation import EvidenceBundle
from substantiate.llm.types import LLMError

log = structlog.get_logger()

SCOUT_NAME = "scout"
# Route names are the ablation names (orchestration.ablation); they stay stable so
# results files keep their meaning. The web route is the stored-first knowledge worker.
TEXT_ROUTES = ("web", "scholarly")
RATIONALE_LIMIT = 500


class Scout:
    name = SCOUT_NAME

    def __init__(self, routes: Mapping[str, Worker]) -> None:
        if not routes:
            raise ValueError("scout needs at least one route")
        self._routes: dict[str, Worker] = dict(routes)

    @property
    def routes(self) -> tuple[str, ...]:
        return tuple(self._routes)

    def route(self, name: str) -> Worker:
        """The worker behind one route (tests and reports read its counts)."""
        return self._routes[name]

    def only(self, names: Iterable[str]) -> Scout:
        """A Scout with the routes named in `names` (ablation and refresh use this)."""
        wanted = set(names)
        return Scout({n: w for n, w in self._routes.items() if n in wanted})

    def run(self, task: WorkerTask, *, budget: Budget) -> WorkerRun:
        share = _split(budget.limits, parts=len(self._routes))
        evidence: list[UUID] = []
        findings: list[Finding] = []
        gaps: list[str] = []
        stored: list[UUID] = []
        rationales: list[str] = []
        spent = Usage()
        for route, worker in self._routes.items():
            if task.deadline is not None and time.time() >= task.deadline:
                # Fast mode: a route that has not started by the deadline is skipped.
                gaps.append(f"{route} skipped for claim {task.claim_id}: time limit")
                continue
            try:
                run = worker.run(task, budget=share)
            except Exception as error:  # one route must not end the others
                # Type name only: the message can carry URLs or keys.
                log.warning(
                    "scout_route_failed", route=route, error_type=type(error).__name__
                )
                gaps.append(f"{route} failed for claim {task.claim_id}")
                spent = spent + _spent_before_failure(error, share)
                continue
            evidence.extend(run.bundle.evidence_ids)
            findings.extend(run.findings)
            gaps.extend(run.gaps)
            stored.extend(run.stored)
            if run.bundle.rationale:
                rationales.append(f"{route}: {run.bundle.rationale}")
            spent = spent + run.budget.spent
        bundle = EvidenceBundle(
            investigation_id=task.investigation_id,
            worker=SCOUT_NAME,
            evidence_ids=tuple(dict.fromkeys(evidence)),
            rationale=(f"{task.reason}: " + " ".join(rationales))[:RATIONALE_LIMIT],
        )
        return WorkerRun(
            bundle=bundle,
            budget=budget.spend(spent),
            gaps=tuple(gaps),
            findings=tuple(findings),
            stored=tuple(dict.fromkeys(stored)),
        )


def _split(limits: Limits, *, parts: int) -> Budget:
    """An empty budget with 1/parts of `limits` for one route."""
    if parts == 1:
        return Budget(limits=limits)
    return Budget(
        limits=Limits(
            max_tokens=max(1, limits.max_tokens // parts),
            max_cost_usd=max(Decimal("0.000001"), limits.max_cost_usd / parts),
            max_calls=max(1, limits.max_calls // parts),
            max_seconds=max(0.001, limits.max_seconds / parts),
        )
    )


def _spent_before_failure(error: Exception, share: Budget) -> Usage:
    """Money a route spent before it failed. Mirrors orchestration.work: only gateway
    errors carry the budget, so any other failure counts as no spend."""
    if isinstance(error, (LLMError, BudgetExceeded)) and error.budget is not None:
        return error.budget.spent.since(share.spent)
    return Usage()
