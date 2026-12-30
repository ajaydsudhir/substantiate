from decimal import Decimal
from uuid import UUID, uuid4

from substantiate.agents.interfaces import SearchReason, WorkerRun, WorkerTask
from substantiate.domain.budget import Budget, Limits, Usage
from substantiate.domain.claims import Claim
from substantiate.domain.enums import VerificationStatus
from substantiate.domain.investigation import EvidenceBundle, Stage
from substantiate.orchestration.assess import ANSWER_NODE, PLAN_NODE
from substantiate.orchestration.contradiction import (
    INVESTIGATE_NODE,
    investigate_node,
    route_after_investigation_check,
    uninvestigated_contradictions,
)
from substantiate.orchestration.state import InvestigationState, initial_state

QUERY = "does tool X support JSON output"


def _limits(calls: int = 50) -> Limits:
    return Limits(
        max_tokens=100_000,
        max_cost_usd=Decimal("5"),
        max_calls=calls,
        max_seconds=600.0,
    )


def _claim(status: VerificationStatus) -> Claim:
    return Claim(
        id=uuid4(),
        investigation_id=uuid4(),
        text=QUERY,
        claim_type="capability",
        verification_status=status,
    )


def _state(
    claims: list[Claim],
    *,
    calls: int = 50,
    spent: Usage | None = None,
    outcome: str | None = None,
    investigated: list[UUID] | None = None,
) -> InvestigationState:
    state = initial_state(
        investigation_id=uuid4(),
        session_id=uuid4(),
        query=QUERY,
        limits=_limits(calls),
        iteration_limit=3,
    )
    state["claims"] = claims
    state["iteration"] = 1
    if spent is not None:
        state["spent"] = spent
    if outcome is not None:
        state["outcome"] = outcome
    if investigated is not None:
        state["investigated"] = investigated
    return state


class CountingWorker:
    name = "web"

    def __init__(self, *, fail: bool = False) -> None:
        self.calls: list[WorkerTask] = []
        self._fail = fail

    def run(self, task: WorkerTask, *, budget: Budget) -> WorkerRun:
        self.calls.append(task)
        if self._fail:
            raise RuntimeError("search provider down")
        budget = budget.charge(Usage(calls=1, cost_usd=Decimal("0.01")))
        bundle = EvidenceBundle(
            investigation_id=task.investigation_id,
            worker=self.name,
            evidence_ids=(uuid4(),),
            rationale="targeted search",
        )
        return WorkerRun(bundle=bundle, budget=budget)


def test_node_does_nothing_without_a_contradicted_claim() -> None:
    worker = CountingWorker()
    state = _state(
        [_claim(VerificationStatus.SUPPORTED), _claim(VerificationStatus.PENDING)]
    )

    assert investigate_node(worker)(state) == {}
    assert worker.calls == []


def test_contradicted_claim_is_searched_once_and_marked_investigated() -> None:
    worker = CountingWorker()
    claim = _claim(VerificationStatus.CONTRADICTED)
    state = _state([claim])

    update = investigate_node(worker)(state)

    assert len(worker.calls) == 1
    assert worker.calls[0].claim_id == claim.id
    assert update["investigated"] == [claim.id]
    assert len(update["bundles"]) == 1
    assert update["spent"].calls == 1
    (event,) = update["trace"]
    assert event.stage is Stage.INVESTIGATE
    assert event.cost_usd == Decimal("0.01")

    # The loop comes back to the node: the claim is not searched again.
    state.update(update)  # ty: ignore[invalid-argument-type]  # node returns a plain dict
    assert uninvestigated_contradictions(state) == []
    assert investigate_node(worker)(state) == {}
    assert len(worker.calls) == 1


def test_each_contradicted_claim_gets_its_own_search() -> None:
    worker = CountingWorker()
    claims = [_claim(VerificationStatus.CONTRADICTED) for _ in range(2)]

    update = investigate_node(worker)(_state(claims))

    assert [call.claim_id for call in worker.calls] == [c.id for c in claims]
    assert update["investigated"] == [c.id for c in claims]


def test_budget_used_up_records_a_gap_and_does_not_search() -> None:
    worker = CountingWorker()
    claim = _claim(VerificationStatus.CONTRADICTED)
    state = _state([claim], calls=1, spent=Usage(calls=1))

    update = investigate_node(worker)(state)

    assert worker.calls == []
    assert update["investigated"] == [claim.id]
    assert any("not investigated" in gap for gap in update["gaps"])


def test_failing_worker_is_a_gap_and_the_claim_is_still_marked_done() -> None:
    worker = CountingWorker(fail=True)
    claim = _claim(VerificationStatus.CONTRADICTED)

    update = investigate_node(worker)(_state([claim]))

    assert update["investigated"] == [claim.id]
    assert update["gaps"] == [f"web failed for claim {claim.id}"]
    assert "search provider down" not in str(update["gaps"])


def test_route_investigates_an_unchecked_contradiction_even_when_stalled() -> None:
    claim = _claim(VerificationStatus.CONTRADICTED)
    state = _state([claim], outcome="stalled")

    assert route_after_investigation_check(state) == INVESTIGATE_NODE


def test_route_after_investigation_uses_the_assess_outcome() -> None:
    claim = _claim(VerificationStatus.CONTRADICTED)
    done = _state([claim], outcome="continue", investigated=[claim.id])
    assert route_after_investigation_check(done) == PLAN_NODE

    stalled = _state([claim], outcome="stalled", investigated=[claim.id])
    assert route_after_investigation_check(stalled) == ANSWER_NODE


def test_investigation_search_is_a_conflict_reason() -> None:
    worker = CountingWorker()
    state = _state([_claim(VerificationStatus.CONTRADICTED)])

    investigate_node(worker)(state)

    assert [call.reason for call in worker.calls] == [SearchReason.CONFLICT]
