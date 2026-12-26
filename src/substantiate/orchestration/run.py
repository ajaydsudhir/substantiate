"""Single entry point: run one investigation on a compiled graph with its limits."""

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, cast
from uuid import UUID, uuid4

from langgraph.graph.state import CompiledStateGraph

from substantiate.domain.budget import Limits, Usage
from substantiate.domain.claims import Claim, EvidenceRelationship
from substantiate.domain.enums import AnswerStatus
from substantiate.domain.investigation import TraceEvent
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
    """Run the graph once for `query`. Stops at the answer, whatever the outcome.

    With `on_stage`, the graph streams: each finished node name goes to the sink
    while the run is in progress. The result is the same either way.
    """
    state = initial_state(
        investigation_id=investigation_id or uuid4(),
        session_id=session_id or uuid4(),
        query=query,
        limits=limits,
        iteration_limit=iteration_limit,
    )
    recursion = STEPS_PER_ROUND * iteration_limit + FIXED_STEPS
    final = _final_state(graph, state, recursion, on_stage)
    return InvestigationResult(
        answer=final["answer"],
        answer_status=AnswerStatus(final["answer_status"]),
        claims=tuple(final.get("claims", [])),
        gaps=tuple(final.get("gaps", [])),
        trace=tuple(final.get("trace", [])),
        spent=final.get("spent", Usage()),
        relationships=tuple(final.get("relationships", [])),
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
