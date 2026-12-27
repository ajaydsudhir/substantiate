"""Single entry point: run one investigation on a compiled graph with its limits."""

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any, cast
from uuid import UUID, uuid4

from langgraph.graph.state import CompiledStateGraph

from substantiate.domain.budget import Limits, Usage
from substantiate.domain.claims import Claim, EvidenceRelationship
from substantiate.domain.enums import AnswerStatus
from substantiate.domain.investigation import TraceEvent
from substantiate.domain.review import ReviewRequest
from substantiate.orchestration.assess import AWAITING_REVIEW
from substantiate.orchestration.state import InvestigationState, initial_state

# LangGraph counts every node run as a step. A round is at most about ten steps: plan,
# workers, verify, assess, then refresh and investigate, each with its own verify.
# The fixed part covers interpret, decompose, reuse and answer, with some margin.
STEPS_PER_ROUND = 10
FIXED_STEPS = 12


@dataclass(frozen=True)
class InvestigationResult:
    answer: str
    answer_status: AnswerStatus
    claims: tuple[Claim, ...]
    gaps: tuple[str, ...]
    trace: tuple[TraceEvent, ...]
    spent: Usage
    relationships: tuple[EvidenceRelationship, ...] = field(default=())
    answer_claim_ids: tuple[UUID, ...] = ()
    answer_confidence: str = "none"
    # The model that wrote the claim text the answer is built from. None if no run
    # reached decompose.
    generator_model: str | None = None


# Receives the name of each graph node as it finishes, in run order.
StageSink = Callable[[str], None]


@dataclass(frozen=True)
class PausedRun:
    """A run stopped at a decision point for a person (ADR 0018).

    `state` is the whole run state, ready for snapshot.encode. Nothing ran after the
    pause, so no worker or model call is made while the run waits.
    """

    request: ReviewRequest
    state: InvestigationState


RunOutcome = InvestigationResult | PausedRun


def start_investigation(
    query: str,
    *,
    session_id: UUID | None = None,
    limits: Limits,
    iteration_limit: int,
    graph: CompiledStateGraph,
    investigation_id: UUID | None = None,
    on_stage: StageSink | None = None,
    review: bool = False,
    review_before_answer: bool = False,
    low_cost: bool = False,
) -> RunOutcome:
    """Run the graph for `query` until it answers or pauses for review.

    With `review=False` the run never pauses. `review_before_answer` also pauses before
    the answer (ADR 0018). With `on_stage`, the graph streams: each finished node name
    goes to the sink while the run is in progress.
    """
    state = initial_state(
        investigation_id=investigation_id or uuid4(),
        session_id=session_id or uuid4(),
        query=query,
        limits=limits,
        iteration_limit=iteration_limit,
        review=review,
        review_before_answer=review_before_answer,
        low_cost=low_cost,
    )
    return advance_investigation(
        state, iteration_limit=iteration_limit, graph=graph, on_stage=on_stage
    )


def resume_investigation(
    paused: Mapping[str, Any],
    *,
    iteration_limit: int,
    graph: CompiledStateGraph,
    on_stage: StageSink | None = None,
) -> RunOutcome:
    """Continue a paused run from its saved state, in any process with a graph.

    The pause is recorded as seen, so the run does not stop at the same point again.
    Recording a person's decision instead is step 254.
    """
    request = paused.get("review_request")
    if request is None:
        raise ValueError("run is not paused for review")
    state = cast(
        InvestigationState,
        {
            **paused,
            "reviewed": [*paused.get("reviewed", []), request.key],
            "review_request": None,
            "resume_at": "assess",
        },
    )
    return advance_investigation(
        state, iteration_limit=iteration_limit, graph=graph, on_stage=on_stage
    )


def run_investigation(
    query: str,
    *,
    session_id: UUID | None = None,
    limits: Limits,
    iteration_limit: int,
    graph: CompiledStateGraph,
    investigation_id: UUID | None = None,
    on_stage: StageSink | None = None,
) -> InvestigationResult:
    """Run the graph once for `query` with review off. Stops at the answer.

    With `on_stage`, the graph streams: each finished node name goes to the sink
    while the run is in progress. The result is the same either way.
    """
    outcome = start_investigation(
        query,
        session_id=session_id,
        limits=limits,
        iteration_limit=iteration_limit,
        graph=graph,
        investigation_id=investigation_id,
        on_stage=on_stage,
    )
    if isinstance(outcome, PausedRun):
        raise RuntimeError("run paused for review; use start_investigation")
    return outcome


def advance_investigation(
    state: InvestigationState,
    *,
    iteration_limit: int,
    graph: CompiledStateGraph,
    on_stage: StageSink | None = None,
) -> RunOutcome:
    """Run the graph from `state` (fresh or resumed) until it answers or pauses."""
    recursion = STEPS_PER_ROUND * iteration_limit + FIXED_STEPS
    final = _final_state(graph, state, recursion, on_stage)
    if final.get("outcome") == AWAITING_REVIEW:
        return PausedRun(
            request=final["review_request"],
            state=cast(InvestigationState, dict(final)),
        )
    claims = tuple(final.get("claims", []))
    claim_ids = {claim.id for claim in claims}
    # Verdicts reused from an earlier run can sit on a question that extraction
    # replaced with its claims. They fed extraction, but no stored claim owns them,
    # and storing them would break the claim foreign key, so they are not returned.
    relationships = tuple(
        rel for rel in final.get("relationships", []) if rel.claim_id in claim_ids
    )
    return InvestigationResult(
        answer=final["answer"],
        answer_status=AnswerStatus(final["answer_status"]),
        claims=claims,
        gaps=tuple(final.get("gaps", [])),
        trace=tuple(final.get("trace", [])),
        spent=final.get("spent", Usage()),
        relationships=relationships,
        answer_claim_ids=tuple(final.get("answer_claim_ids", [])),
        answer_confidence=final["answer_confidence"],
        generator_model=final.get("generator_model"),
    )


def _final_state(
    graph: CompiledStateGraph,
    state: InvestigationState,
    recursion: int,
    on_stage: StageSink | None,
) -> dict[str, Any]:
    if on_stage is None:
        final: dict[str, Any] = graph.invoke(state, {"recursion_limit": recursion})
        return final
    latest: dict[str, Any] = {}
    stream = graph.stream(
        state,
        {"recursion_limit": recursion},
        stream_mode=["updates", "values"],
    )
    for mode, chunk in stream:
        if mode == "updates":
            for node in chunk:
                on_stage(node)
        else:
            latest = cast(dict[str, Any], chunk)
    return latest


Runner = Callable[[str, Limits], InvestigationResult]


def runner(graph: CompiledStateGraph, *, iteration_limit: int) -> Runner:
    """A query-and-limits function over one compiled graph, for callers that do not
    import LangGraph (the evaluation variants)."""

    def run(query: str, limits: Limits) -> InvestigationResult:
        return run_investigation(
            query, limits=limits, iteration_limit=iteration_limit, graph=graph
        )

    return run
