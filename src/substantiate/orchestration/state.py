"""Investigation state for the LangGraph graph (ADR 0009).

The orchestrator owns all state. A node returns only the keys it changes.
Lists that parallel workers write to use `operator.add`, so results join in
arrival order. Every other key has one writer per step. The domain models are
the record: this state holds them while a run is in progress, and
`investigation_from_state` maps the run to the domain `Investigation`.

Only this package imports LangGraph (architecture section 3, import-linter contract).
"""

import operator
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, datetime
from typing import Annotated, Final, TypedDict
from uuid import UUID

from substantiate.agents.interfaces import Finding
from substantiate.domain.budget import Budget, Limits, Usage
from substantiate.domain.claims import Claim, EvidenceRelationship
from substantiate.domain.enums import Modality, QueryType, SourceType
from substantiate.domain.investigation import (
    EvidenceBundle,
    Investigation,
    InvestigationStatus,
    TraceEvent,
)
from substantiate.domain.review import ReviewRequest
from substantiate.sources.descriptor import Domain

# The round in which a claim left INSUFFICIENT gets its one retry (sufficiency rule, 1).
# Dispatch searches it then; assess treats the claim as retried from then on.
RETRY_ROUND: Final = 2


class BudgetExhausted(Exception):
    """Nothing is left of the investigation limits for another call."""


@dataclass(frozen=True)
class SourceFacts:
    """What the assess node needs to know about one stored evidence item's source."""

    origin: str
    source_type: SourceType
    modality: Modality
    published_on: date | None


def _merge_sources(
    old: Mapping[UUID, SourceFacts], new: Mapping[UUID, SourceFacts]
) -> dict[UUID, SourceFacts]:
    return {**old, **new}


def _merge_answers(
    old: Mapping[UUID, list[UUID]], new: Mapping[UUID, list[UUID]]
) -> dict[UUID, list[UUID]]:
    return {**old, **new}


class InvestigationState(TypedDict, total=False):
    investigation_id: UUID
    session_id: UUID
    query: str
    query_type: QueryType
    # Domains the interpret step chose; they select add-on sources (ADR 0029).
    domains: tuple[Domain, ...]
    # The investigation questions, as the decompose node wrote them. They drive
    # retrieval only; they never become answer sentences (ADR 0017).
    questions: list[Claim]
    # Question id -> ids of the claims extracted for it (step 249). A question with
    # no entry is not addressed, so the run keeps searching for it.
    answers: Annotated[dict[UUID, list[UUID]], _merge_answers]
    # (question id, evidence id) pairs the extract node has already judged.
    extracted_pairs: Annotated[list[tuple[UUID, UUID]], operator.add]
    claims: list[Claim]
    # Set by the decompose node: the model that wrote the claim text, which the answer
    # is composed from. The judge's provider check uses it.
    generator_model: str
    limits: Limits
    iteration: int
    iteration_limit: int
    # Each node adds the usage it spent. A reducer keeps parallel updates correct.
    spent: Annotated[Usage, operator.add]
    bundles: Annotated[list[EvidenceBundle], operator.add]
    # (claim id, evidence id) pairs that workers found this run; verify reads them.
    retrieved: Annotated[list[tuple[UUID, UUID]], operator.add]
    # Evidence ids that came from the stored knowledge base. Verify checks them first.
    stored: Annotated[list[UUID], operator.add]
    sources: Annotated[dict[UUID, SourceFacts], _merge_sources]
    # Claims the investigate node has searched for (contradiction, commit 160).
    investigated: Annotated[list[UUID], operator.add]
    # Claims whose newest supporting source is too old. Set by assess each round.
    stale: list[UUID]
    # Claims the refresh node has searched for (outdated evidence, commit 161).
    refreshed: Annotated[list[UUID], operator.add]
    # Set by the assess node each round: the decision and why.
    outcome: str
    # The advisory check's answer from the last assess, or None when it did not run.
    # The answer node reads it, so a "no" still counts when the loop stops.
    advisory_passed: bool | None
    open_gaps: list[str]
    # Set by the answer node: the status name and the text shown to the user.
    answer_status: str
    answer: str
    # The claim ids of the answer's sentences, in the order they appear in the body.
    answer_claim_ids: list[UUID]
    # Set by the answer node: the rule-based confidence next to answer_status.
    answer_confidence: str
    # Evidence items this round that were not known before. -1 before round one.
    new_sources: int
    # Retrieved pairs the last verify round left for a later round (over the cap).
    unverified: int
    findings: Annotated[list[Finding], operator.add]
    relationships: Annotated[list[EvidenceRelationship], operator.add]
    gaps: Annotated[list[str], operator.add]
    trace: Annotated[list[TraceEvent], operator.add]
    # Human review (ADR 0018). Off unless the investigation asks for it.
    review_enabled: bool
    review_before_answer: bool
    # Low-cost mode (see API `low_cost`). Kept so a resumed run uses the same models.
    low_cost: bool
    # Wall-clock time (epoch seconds) after which the time gate stops new search
    # rounds, or None when the gate is off. Kept in the state so a resumed run keeps
    # its deadline.
    gate_deadline: float | None
    # Keys of the decision points already reviewed, so a resumed run does not pause
    # again for the same point.
    reviewed: Annotated[list[str], operator.add]
    # The decision point the run is paused at, or None.
    review_request: ReviewRequest | None
    # Human decisions (ADR 0018). Applied before a paused run continues.
    # (claim id, evidence id) pairs a person dropped: never counted, never judged again.
    dropped: Annotated[list[tuple[UUID, UUID]], operator.add]
    # Claims a person confirmed as sufficient: they no longer hold the loop open.
    confirmed: Annotated[list[UUID], operator.add]
    # Search requests from the last decision, as (claim id, hint). Plan consumes them.
    search_requested: list[tuple[UUID, str]]
    # Claims plan sent back out for search this round, and their hints.
    searching: list[UUID]
    search_hints: dict[UUID, str]
    # Search requests granted so far, counted against the settings limit.
    review_searches: int
    # Where a resumed run re-enters the graph: "plan", "verify" or "assess".
    resume_at: str


def initial_state(
    *,
    investigation_id: UUID,
    session_id: UUID,
    query: str,
    limits: Limits,
    iteration_limit: int,
    review: bool = False,
    review_before_answer: bool = False,
    low_cost: bool = False,
    gate_deadline: float | None = None,
) -> InvestigationState:
    if iteration_limit < 1:
        raise ValueError("iteration_limit must be at least 1")
    if not query.strip():
        raise ValueError("query must not be blank")
    return InvestigationState(
        investigation_id=investigation_id,
        session_id=session_id,
        query=query,
        claims=[],
        limits=limits,
        spent=Usage(),
        iteration=0,
        iteration_limit=iteration_limit,
        review_enabled=review,
        review_before_answer=review_before_answer,
        low_cost=low_cost,
        gate_deadline=gate_deadline,
        reviewed=[],
        review_request=None,
    )


def time_gate_expired(state: InvestigationState, now: float) -> bool:
    """True once the run's time gate has passed. Always False when the gate is off."""
    deadline = state.get("gate_deadline")
    return deadline is not None and now >= deadline


def question_ids(state: InvestigationState) -> frozenset[UUID]:
    """Ids of the investigation questions. Their status is set by extraction only."""
    return frozenset(q.id for q in state.get("questions", []))


def remaining(state: InvestigationState, *, parts: int = 1) -> Budget:
    """A zero-spend budget for one node: what is left, split into `parts` shares.

    A node spends from this budget and returns its usage as `spent`; the reducer
    adds it up. Parallel nodes each take one share, so together they cannot pass
    the investigation limits. Raises BudgetExhausted when a share would be empty.
    """
    if parts < 1:
        raise ValueError("parts must be at least 1")
    limits = state["limits"]
    spent = state.get("spent", Usage())
    tokens = (limits.max_tokens - spent.tokens) // parts
    calls = (limits.max_calls - spent.calls) // parts
    cost = (limits.max_cost_usd - spent.cost_usd) / parts
    seconds = (limits.max_seconds - spent.seconds) / parts
    if tokens < 1 or calls < 1 or cost <= 0 or seconds <= 0:
        raise BudgetExhausted("investigation budget is used up")
    return Budget(
        limits=Limits(
            max_tokens=tokens,
            max_cost_usd=cost,
            max_calls=calls,
            max_seconds=seconds,
        )
    )


def investigation_from_state(
    state: InvestigationState,
    *,
    created_at: datetime,
    status: InvestigationStatus,
) -> Investigation:
    return Investigation(
        id=state["investigation_id"],
        session_id=state["session_id"],
        query=state["query"],
        query_type=state.get("query_type"),
        status=status,
        created_at=created_at,
    )
