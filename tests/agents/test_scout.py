"""Scout: routes merge into one bundle, a failing route is a gap, budget is split, and
the module never reads a source in full."""

import ast
from decimal import Decimal
from pathlib import Path
from uuid import UUID, uuid4

import pytest

from substantiate.agents.interfaces import WorkerRun, WorkerTask
from substantiate.agents.scout import Scout
from substantiate.domain.budget import Budget, Limits, Usage
from substantiate.domain.investigation import EvidenceBundle

INVESTIGATION = uuid4()
SCOUT_PATH = Path(__file__).resolve().parents[2] / "src/substantiate/agents/scout.py"


def _budget(calls: int = 100) -> Budget:
    return Budget(
        limits=Limits(
            max_tokens=10_000,
            max_cost_usd=Decimal("1.00"),
            max_calls=calls,
            max_seconds=60.0,
        )
    )


def _task() -> WorkerTask:
    return WorkerTask(investigation_id=INVESTIGATION, claim_id=uuid4(), query="q")


class FakeRoute:
    def __init__(
        self,
        name: str,
        evidence: tuple[UUID, ...] = (),
        *,
        fail: bool = False,
        spend_calls: int = 1,
    ) -> None:
        self.name = name
        self.evidence = evidence
        self.fail = fail
        self.spend_calls = spend_calls
        self.budgets: list[Budget] = []

    def run(self, task: WorkerTask, *, budget: Budget) -> WorkerRun:
        self.budgets.append(budget)
        if self.fail:
            raise RuntimeError("upstream down: https://secret.example/?key=abc")
        return WorkerRun(
            bundle=EvidenceBundle(
                investigation_id=task.investigation_id,
                worker=self.name,
                evidence_ids=self.evidence,
                rationale=f"{self.name} found {len(self.evidence)}",
            ),
            budget=budget.spend(Usage(calls=self.spend_calls)),
            stored=self.evidence[:1] if self.name == "web" else (),
        )


def test_routes_merge_into_one_scout_bundle() -> None:
    a, b, c = uuid4(), uuid4(), uuid4()
    scout = Scout(
        {
            "web": FakeRoute("web", (a, b)),
            "scholarly": FakeRoute("scholarly", (b, c)),
        }
    )

    run = scout.run(_task(), budget=_budget())

    assert run.bundle.worker == "scout"
    assert run.bundle.evidence_ids == (a, b, c)  # order kept, duplicate b once
    assert run.stored == (a,)
    assert (
        run.bundle.rationale == "initial: web: web found 2 scholarly: scholarly found 2"
    )


def test_failing_route_becomes_a_gap_and_the_others_still_run() -> None:
    kept = uuid4()
    scout = Scout(
        {
            "web": FakeRoute("web", fail=True),
            "scholarly": FakeRoute("scholarly", (kept,)),
        }
    )

    run = scout.run(_task(), budget=_budget())

    assert run.bundle.evidence_ids == (kept,)
    assert len(run.gaps) == 1
    assert run.gaps[0].startswith("web failed for claim")


def test_failure_text_with_a_url_or_key_is_not_in_the_gap() -> None:
    scout = Scout({"web": FakeRoute("web", fail=True)})

    run = scout.run(_task(), budget=_budget())

    # The fake raises a URL with a key. Neither can appear in the gap, and a random
    # claim UUID cannot contain either substring, so the check cannot flake.
    assert all("https://" not in gap and "key=abc" not in gap for gap in run.gaps)


def test_each_route_gets_an_equal_share_of_the_budget() -> None:
    web, scholarly = FakeRoute("web"), FakeRoute("scholarly")
    Scout({"web": web, "scholarly": scholarly}).run(_task(), budget=_budget(100))

    assert web.budgets[0].limits.max_calls == 50
    assert scholarly.budgets[0].limits.max_calls == 50


def test_spend_of_every_route_is_added_to_the_scout_budget() -> None:
    scout = Scout(
        {
            "web": FakeRoute("web", spend_calls=3),
            "scholarly": FakeRoute("scholarly", spend_calls=4),
        }
    )

    run = scout.run(_task(), budget=_budget(100))

    assert run.budget.spent.calls == 7


def test_only_keeps_the_named_routes_and_shares_their_workers() -> None:
    web = FakeRoute("web")
    scout = Scout({"web": web, "scholarly": FakeRoute("scholarly")})

    only_web = scout.only(["web"])

    assert only_web.routes == ("web",)
    assert only_web.route("web") is web


def test_a_scout_needs_at_least_one_route() -> None:
    with pytest.raises(ValueError, match="at least one route"):
        Scout({})
    with pytest.raises(ValueError, match="at least one route"):
        Scout({"web": FakeRoute("web")}).only([])


def test_scout_module_never_reads_a_source_in_full_or_judges_support() -> None:
    # The Reader reads and the Verifier judges. The Scout may import neither.
    tree = ast.parse(SCOUT_PATH.read_text())
    imported = {
        node.module
        for node in ast.walk(tree)
        if isinstance(node, ast.ImportFrom) and node.module
    }
    forbidden = (
        "substantiate.agents.reader",
        "substantiate.verification",
        "substantiate.ingestion",
    )
    assert not [m for m in imported if m.startswith(forbidden)]


def test_routes_after_the_deadline_do_not_start() -> None:
    # Fast mode: the deadline has passed, so no route runs and the gap says why.
    web, scholarly = FakeRoute("web"), FakeRoute("scholarly")
    scout = Scout({"web": web, "scholarly": scholarly})
    task = WorkerTask(
        investigation_id=INVESTIGATION,
        claim_id=uuid4(),
        query="q",
        deadline=0.0,
    )

    run = scout.run(task, budget=_budget())

    assert web.budgets == [] and scholarly.budgets == []
    assert run.bundle.evidence_ids == ()
    assert len(run.gaps) == 2
    assert all(
        gap.endswith("skipped for claim " + str(task.claim_id) + ": time limit")
        for gap in run.gaps
    )


def test_routes_before_the_deadline_run_normally() -> None:
    web = FakeRoute("web", (uuid4(),))
    scout = Scout({"web": web})
    task = WorkerTask(
        investigation_id=INVESTIGATION,
        claim_id=uuid4(),
        query="q",
        deadline=10**12,
    )

    run = scout.run(task, budget=_budget())

    assert len(web.budgets) == 1
    assert len(run.bundle.evidence_ids) == 1
