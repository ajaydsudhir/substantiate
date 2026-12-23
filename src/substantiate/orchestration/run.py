"""Single entry point: run one investigation on a compiled graph with its limits."""

from collections.abc import Callable
from dataclasses import dataclass
from uuid import UUID, uuid4

from langgraph.graph.state import CompiledStateGraph

from substantiate.domain.budget import Limits, Usage
from substantiate.domain.claims import Claim
from substantiate.domain.enums import AnswerStatus
from substantiate.domain.investigation import TraceEvent
from substantiate.orchestration.state import initial_state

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


def run_investigation(
    query: str,
    *,
    session_id: UUID | None = None,
    limits: Limits,
    iteration_limit: int,
    graph: CompiledStateGraph,
) -> InvestigationResult:
    """Run the graph once for `query`. Stops at the answer, whatever the outcome."""
    state = initial_state(
        investigation_id=uuid4(),
        session_id=session_id or uuid4(),
        query=query,
        limits=limits,
        iteration_limit=iteration_limit,
    )
    recursion = STEPS_PER_ROUND * iteration_limit + FIXED_STEPS
    final = graph.invoke(state, {"recursion_limit": recursion})
    return InvestigationResult(
        answer=final["answer"],
        answer_status=AnswerStatus(final["answer_status"]),
        claims=tuple(final.get("claims", [])),
        gaps=tuple(final.get("gaps", [])),
        trace=tuple(final.get("trace", [])),
        spent=final.get("spent", Usage()),
    )


Runner = Callable[[str, Limits], InvestigationResult]


def runner(graph: CompiledStateGraph, *, iteration_limit: int) -> Runner:
    """A query-and-limits function over one compiled graph, for callers that do not
    import LangGraph (the evaluation variants)."""

    def run(query: str, limits: Limits) -> InvestigationResult:
        return run_investigation(
            query, limits=limits, iteration_limit=iteration_limit, graph=graph
        )

    return run
