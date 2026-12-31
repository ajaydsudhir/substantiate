"""Intake nodes: interpret the query, then decompose it into claims (architecture 4.1).

Both nodes are serial and spend from `remaining(state)`. A model failure is not
caught here: without a query type or claims the investigation cannot continue,
so the error reaches the entry point, which records the run as failed.
"""

from collections.abc import Callable
from decimal import Decimal
from typing import Any
from uuid import uuid4

from substantiate.domain.investigation import AgentName, Stage, TraceEvent
from substantiate.llm.types import LLMClient
from substantiate.orchestration.state import InvestigationState, remaining
from substantiate.sources.catalog import CATALOG
from substantiate.sources.registry import in_domains
from substantiate.verification.decompose import decompose, to_claims
from substantiate.verification.interpret import interpret

Node = Callable[[InvestigationState], dict[str, Any]]


def trace_event(
    state: InvestigationState,
    stage: Stage,
    decision: dict[str, Any],
    cost_usd: Decimal,
    *,
    agent: AgentName,
) -> TraceEvent:
    """One decision in the trace, with the agent that made it. `sequence` follows the
    trace written so far."""
    return TraceEvent(
        id=uuid4(),
        investigation_id=state["investigation_id"],
        sequence=len(state.get("trace", [])),
        stage=stage,
        decision=decision,
        cost_usd=cost_usd,
        agent=agent,
    )


def interpret_node(
    client: LLMClient, configured_keys: frozenset[str] = frozenset()
) -> Node:
    def node(state: InvestigationState) -> dict[str, Any]:
        budget = remaining(state)
        result = interpret(state["query"], client=client, budget=budget)
        cost = result.budget.spent.cost_usd
        events = [
            trace_event(
                state,
                Stage.INTERPRET,
                {"query_type": result.output.query_type.value},
                cost,
                agent=AgentName.ORCHESTRATOR,
            )
        ]
        # One event per add-on source the chosen domains would search but cannot:
        # its credential is not set (ADR 0029). Sequence numbers follow the trace.
        base = len(state.get("trace", []))
        for skipped in in_domains(CATALOG, result.output.domains, configured_keys):
            if skipped.enabled:
                continue
            events.append(
                TraceEvent(
                    id=uuid4(),
                    investigation_id=state["investigation_id"],
                    sequence=base + len(events),
                    stage=Stage.INTERPRET,
                    decision={
                        "source": skipped.source.id,
                        "outcome": "not searched",
                        "reason": "no key",
                        "variable": skipped.source.credential_env or "",
                    },
                    cost_usd=Decimal(0),
                    agent=AgentName.ORCHESTRATOR,
                )
            )
        return {
            "query_type": result.output.query_type,
            "domains": result.output.domains,
            "spent": result.budget.spent,
            "trace": events,
        }

    return node


def decompose_node(client: LLMClient) -> Node:
    def node(state: InvestigationState) -> dict[str, Any]:
        query_type = state["query_type"]  # set by the interpret node
        budget = remaining(state)
        result = decompose(state["query"], query_type, client=client, budget=budget)
        claims = to_claims(
            result.output,
            query_type=query_type,
            investigation_id=state["investigation_id"],
        )
        # The answer's gaps tell the reader which sense the claims assume.
        note = result.output.sense_note.strip()
        return {
            "claims": claims,
            "questions": claims,
            "gaps": [f"sense: {note}"] if note else [],
            "generator_model": result.model,
            "spent": result.budget.spent,
            "trace": [
                trace_event(
                    state,
                    Stage.DECOMPOSE,
                    {"claims": len(claims)},
                    result.budget.spent.cost_usd,
                    agent=AgentName.ORCHESTRATOR,
                )
            ],
        }

    return node
