"""Single entry point: run one investigation on a compiled graph with its limits."""

import time
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any, cast
from uuid import UUID, uuid4

from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.base import BaseCheckpointSaver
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


# One event per node start ("start") and node end ("end"). See `_activity_event`.
StageSink = Callable[[dict[str, Any]], None]

# Who works in each node, for the live activity view. Other nodes show their own name.
AGENT_BY_NODE: dict[str, str] = {
    "interpret": "orchestrator",
    "decompose": "orchestrator",
    "reuse": "orchestrator",
    "plan": "orchestrator",
    "assess": "orchestrator",
    "contradiction": "orchestrator",
    "investigate": "scout",
    "refresh": "scout",
    "verify": "verifier",
    "extract": "verifier",
    "answer": "writer",
    "review": "orchestrator",
}


def _activity_event(kind: str, node: str, task_input: Any = None) -> dict[str, Any]:
    """One live-activity event. The claim text comes from a worker's payload, if any."""
    claim = task_input.get("claim") if isinstance(task_input, dict) else None
    text = getattr(claim, "text", None)
    return {
        "event": kind,
        "node": node,
        "agent": AGENT_BY_NODE.get(node, node),
        "claim": text[:200] if isinstance(text, str) else None,
    }


@dataclass(frozen=True)
class PausedRun:
    """A run stopped at a decision point for a person (ADR 0018).

    `state` is the whole run state, ready for snapshot.encode. Nothing ran after the
    pause, so no worker or model call is made while the run waits.
    """

    request: ReviewRequest
    state: InvestigationState


@dataclass(frozen=True)
class CancelledRun:
    """A run stopped on request at a node boundary (task 7.5).

    `spent` covers every node that finished before the stop, so it is kept.
    """

    spent: Usage


RunOutcome = InvestigationResult | PausedRun | CancelledRun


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
    time_gate_seconds: int | None = None,
    cancelled: Callable[[], bool] | None = None,
) -> RunOutcome:
    """Run the graph for `query` until it answers or pauses for review.

    With `review=False` the run never pauses. `review_before_answer` also pauses before
    the answer (ADR 0018). With `on_stage`, the graph streams: each node start and
    finish goes to the sink while the run is in progress.
    """
    run_id = investigation_id or uuid4()
    # The time gate counts wall-clock time from here, so it includes any review pause.
    gate_deadline = (
        None if time_gate_seconds is None else time.time() + time_gate_seconds
    )
    state = initial_state(
        investigation_id=run_id,
        session_id=session_id or uuid4(),
        query=query,
        limits=limits,
        iteration_limit=iteration_limit,
        review=review,
        review_before_answer=review_before_answer,
        low_cost=low_cost,
        gate_deadline=gate_deadline,
    )
    return advance_investigation(
        state,
        iteration_limit=iteration_limit,
        graph=graph,
        on_stage=on_stage,
        thread_id=str(run_id),
        cancelled=cancelled,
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

    With `on_stage`, the graph streams: each node start and finish goes to the sink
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
    if not isinstance(outcome, InvestigationResult):
        raise RuntimeError("run did not answer; use start_investigation")
    return outcome


def advance_investigation(
    state: InvestigationState,
    *,
    iteration_limit: int,
    graph: CompiledStateGraph,
    on_stage: StageSink | None = None,
    thread_id: str | None = None,
    cancelled: Callable[[], bool] | None = None,
) -> RunOutcome:
    """Run the graph from `state` (fresh or resumed) until it answers or pauses.

    With `thread_id` and a checkpointing graph, a run that already has a checkpoint
    continues from its last finished node instead of starting again (task 7.4)."""
    recursion = STEPS_PER_ROUND * iteration_limit + FIXED_STEPS
    final, stopped = _final_state(
        graph, state, recursion, on_stage, thread_id, cancelled
    )
    if stopped:
        return CancelledRun(spent=final.get("spent", Usage()))
    if final.get("outcome") == AWAITING_REVIEW:
        return PausedRun(
            request=final["review_request"],
            state=cast(InvestigationState, dict(final)),
        )
    claims = mark_human_confirmed(final.get("claims", []), final.get("confirmed", []))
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


def mark_human_confirmed(
    claims: Iterable[Claim], confirmed: Iterable[UUID]
) -> tuple[Claim, ...]:
    """The claims, with `human_confirmed` set for each id a person confirmed."""
    ids = set(confirmed)
    return tuple(
        claim.model_copy(update={"human_confirmed": claim.id in ids})
        for claim in claims
    )


def _final_state(
    graph: CompiledStateGraph,
    state: InvestigationState,
    recursion: int,
    on_stage: StageSink | None,
    thread_id: str | None = None,
    cancelled: Callable[[], bool] | None = None,
) -> tuple[dict[str, Any], bool]:
    """Run the graph to its end or pause. Returns the final state and whether a
    stop was requested. `cancelled` is read after each finished node, from the full
    state of that node, so the spend of the node is in the returned state."""
    config: RunnableConfig = {"recursion_limit": recursion}
    # None as input tells LangGraph to continue the thread from its latest checkpoint.
    graph_input: Any = state
    saver = graph.checkpointer
    if thread_id is not None and isinstance(saver, BaseCheckpointSaver):
        config["configurable"] = {"thread_id": thread_id}
        if saver.get_tuple(config) is not None:
            graph_input = None
    if on_stage is None and cancelled is None:
        final: dict[str, Any] = graph.invoke(graph_input, config)
        return final, False
    latest: dict[str, Any] = {}
    stream = graph.stream(
        graph_input,
        config,
        stream_mode=["updates", "values", "tasks"],
    )
    for mode, chunk in stream:
        if mode == "tasks":
            # A task start carries its input; a task result does not.
            task = cast(dict[str, Any], chunk)
            if on_stage is not None and "input" in task:
                on_stage(_activity_event("start", str(task["name"]), task["input"]))
            continue
        if mode == "updates":
            if on_stage is not None:
                for node in cast(dict[str, Any], chunk):
                    on_stage(_activity_event("end", node))
            continue
        latest = cast(dict[str, Any], chunk)
        # A finished answer or a pause is kept: nothing more would run anyway.
        ends = latest.get("answer") is not None or (
            latest.get("outcome") == AWAITING_REVIEW
        )
        if cancelled is not None and not ends and cancelled():
            return latest, True
    return latest, False


Runner = Callable[[str, Limits], InvestigationResult]


def runner(graph: CompiledStateGraph, *, iteration_limit: int) -> Runner:
    """A query-and-limits function over one compiled graph, for callers that do not
    import LangGraph (the evaluation variants)."""

    def run(query: str, limits: Limits) -> InvestigationResult:
        return run_investigation(
            query, limits=limits, iteration_limit=iteration_limit, graph=graph
        )

    return run
