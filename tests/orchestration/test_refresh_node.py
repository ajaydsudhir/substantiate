from datetime import date
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

from substantiate.agents.interfaces import SearchReason, WorkerRun, WorkerTask
from substantiate.domain.budget import Budget, Limits, Usage
from substantiate.domain.claims import (
    Claim,
    EvidenceRelationship,
    RequiredEvidence,
    TemporalScope,
)
from substantiate.domain.enums import (
    Modality,
    RelationshipType,
    SourceType,
    VerificationMethod,
    VerificationStatus,
)
from substantiate.domain.investigation import EvidenceBundle, Stage
from substantiate.orchestration.assess import (
    ANSWER_NODE,
    MAX_EVIDENCE_AGE_DAYS,
    PLAN_NODE,
    assess_node,
)
from substantiate.orchestration.contradiction import INVESTIGATE_NODE
from substantiate.orchestration.refresh import (
    REFRESH_NODE,
    refresh_node,
    route_after_followups,
    stale_claims,
)
from substantiate.orchestration.state import (
    InvestigationState,
    SourceFacts,
    initial_state,
)
from substantiate.verification.relationship import status_for

TODAY = date(2026, 12, 1)
OLD = date(2024, 1, 1)  # about 1061 days before TODAY, over the 730-day limit
RECENT = date(2026, 6, 1)
QUERY = "does tool X support JSON output"


def _claim(
    scope: TemporalScope | None = None,
    status: VerificationStatus = VerificationStatus.SUPPORTED,
    required: RequiredEvidence | None = None,
) -> Claim:
    return Claim(
        id=uuid4(),
        investigation_id=uuid4(),
        text=QUERY,
        claim_type="capability",
        verification_status=status,
        temporal_scope=scope or TemporalScope(),
        required_evidence=required or RequiredEvidence(),
    )


def _state(
    claim: Claim,
    *,
    published: date,
    refreshed: list[UUID] | None = None,
) -> InvestigationState:
    """A round where `claim` is supported by one source published on `published`."""
    evidence = uuid4()
    state = initial_state(
        investigation_id=uuid4(),
        session_id=uuid4(),
        query=QUERY,
        limits=Limits(
            max_tokens=100_000,
            max_cost_usd=Decimal("5"),
            max_calls=50,
            max_seconds=600.0,
        ),
        iteration_limit=3,
    )
    state["claims"] = [claim]
    state["iteration"] = 1
    state["new_sources"] = 1
    state["relationships"] = [
        EvidenceRelationship(
            claim_id=claim.id,
            evidence_id=evidence,
            relationship_type=RelationshipType.SUPPORTS,
            explanation="quoted",
            verification_method=VerificationMethod.MODEL,
            verification_status=status_for(RelationshipType.SUPPORTS),
            verifier_model="m",
            prompt_version="p",
        )
    ]
    state["sources"] = {
        evidence: SourceFacts(
            origin="doi:10.1000/primary",
            source_type=SourceType.PEER_REVIEWED_PAPER,
            modality=Modality.TEXT,
            published_on=published,
        )
    }
    if refreshed is not None:
        state["refreshed"] = refreshed
    return state


def _merged(state: InvestigationState, update: dict[str, Any]) -> InvestigationState:
    """Apply a node's update to a state as a plain dict merge (no reducers)."""
    return {**state, **update}


def _assess(state: InvestigationState) -> dict[str, Any]:
    return assess_node(None, today=lambda: TODAY)(state)


class CountingWorker:
    name = "web"

    def __init__(self) -> None:
        self.calls: list[WorkerTask] = []

    def run(self, task: WorkerTask, *, budget: Budget) -> WorkerRun:
        self.calls.append(task)
        budget = budget.charge(Usage(calls=1, cost_usd=Decimal("0.01")))
        bundle = EvidenceBundle(
            investigation_id=task.investigation_id,
            worker=self.name,
            evidence_ids=(uuid4(),),
            rationale="newer sources",
        )
        return WorkerRun(bundle=bundle, budget=budget)


def test_claim_with_evidence_older_than_the_limit_is_stale() -> None:
    claim = _claim()
    state = _state(claim, published=OLD)

    update = _assess(state)

    assert (TODAY - OLD).days > MAX_EVIDENCE_AGE_DAYS
    assert update["stale"] == [claim.id]
    # Old but dated evidence still counts as sufficient: only a search is added.
    assert update["outcome"] == "sufficient"


def test_claim_with_recent_evidence_is_not_stale() -> None:
    claim = _claim()
    assert _assess(_state(claim, published=RECENT))["stale"] == []


def test_period_bounded_claim_is_not_stale_for_old_evidence() -> None:
    # The period ends in 2024, so 2023 evidence is in scope: no age limit applies.
    claim = _claim(TemporalScope(end=date(2024, 12, 31)))
    state = _state(claim, published=date(2023, 6, 1))

    assert _assess(state)["stale"] == []


def test_refreshed_claim_is_no_longer_stale() -> None:
    claim = _claim()
    state = _state(claim, published=OLD, refreshed=[claim.id])

    assert _assess(state)["stale"] == []


def test_refresh_searches_each_stale_claim_once_and_marks_it() -> None:
    worker = CountingWorker()
    claim = _claim()
    state = _state(claim, published=OLD)
    state = _merged(state, _assess(state))
    assert stale_claims(state) == [claim]

    update = refresh_node(worker)(state)

    assert [call.claim_id for call in worker.calls] == [claim.id]
    assert update["refreshed"] == [claim.id]
    assert update["spent"].calls == 1
    (event,) = update["trace"]
    assert event.stage is Stage.REFRESH

    state = _merged(state, update)
    assert stale_claims(state) == []
    assert refresh_node(worker)(state) == {}
    assert len(worker.calls) == 1


def test_refresh_budget_used_up_records_a_gap_and_does_not_search() -> None:
    worker = CountingWorker()
    claim = _claim()
    state = _state(claim, published=OLD)
    state = _merged(state, _assess(state))
    state["spent"] = Usage(calls=50)

    update = refresh_node(worker)(state)

    assert worker.calls == []
    assert update["refreshed"] == [claim.id]
    assert any("not refreshed" in gap for gap in update["gaps"])


def test_route_refreshes_before_the_answer_and_then_moves_on() -> None:
    claim = _claim()
    state = _state(claim, published=OLD)
    state = _merged(state, _assess(state))
    assert route_after_followups(state) == REFRESH_NODE

    state["refreshed"] = [claim.id]
    state["outcome"] = "continue"
    assert route_after_followups(state) == PLAN_NODE

    state["outcome"] = "sufficient"
    assert route_after_followups(state) == ANSWER_NODE


def test_unchecked_contradiction_is_routed_before_the_answer() -> None:
    claim = _claim(status=VerificationStatus.CONTRADICTED)
    state = _state(claim, published=RECENT)
    state["outcome"] = "stalled"

    assert route_after_followups(state) == INVESTIGATE_NODE


TWO_SOURCES = RequiredEvidence(min_independent_sources=2)


def test_supported_claim_with_short_corroboration_is_searched_again() -> None:
    claim = _claim(required=TWO_SOURCES)  # one supporting source, two required
    state = _state(claim, published=RECENT)

    update = _assess(state)

    assert update["stale"] == [claim.id]
    assert update["outcome"] == "continue"  # the corroboration gap is still open


def test_claim_with_enough_independent_sources_is_not_searched_again() -> None:
    claim = _claim()  # one source required, one found
    assert _assess(_state(claim, published=RECENT))["stale"] == []


def test_insufficient_claim_is_not_searched_for_corroboration() -> None:
    # Insufficient claims take the retry round, not the refresh node.
    claim = _claim(required=TWO_SOURCES, status=VerificationStatus.INSUFFICIENT)
    assert _assess(_state(claim, published=RECENT))["stale"] == []


def test_short_corroboration_is_searched_once_then_routed_on() -> None:
    worker = CountingWorker()
    claim = _claim(required=TWO_SOURCES)
    state = _merged(
        _state(claim, published=RECENT), _assess(_state(claim, published=RECENT))
    )
    assert route_after_followups(state) == REFRESH_NODE

    state = _merged(state, refresh_node(worker)(state))
    assert [call.claim_id for call in worker.calls] == [claim.id]
    assert route_after_followups(state) != REFRESH_NODE


def test_refresh_search_is_a_stale_reason() -> None:
    worker = CountingWorker()
    state = _state(_claim(), published=OLD)
    state = _merged(state, _assess(state))

    refresh_node(worker)(state)

    assert [call.reason for call in worker.calls] == [SearchReason.STALE]
