"""Plan and dispatch: assign open claims to workers by evidence requirement.

Dispatch uses LangGraph `Send` (ADR 0009): the number of (claim, worker) pairs
changes every round, so the edges cannot be fixed in advance. Text workers take
every open claim. The multimodal worker takes only claims whose evidence must
include a table, figure or chart, so a text-only claim never reaches it.

The round's budget is split evenly across its sends. Each send gets one share
and spends only from that share, so parallel workers cannot pass the limits
together. When no claim is open, or nothing is left to spend, dispatch returns
the name of the assess node so the loop can decide to stop.
"""

import time
from collections.abc import Callable, Mapping
from decimal import Decimal
from typing import Any, Final

from langgraph.types import Send

from substantiate.agents.interfaces import SearchReason
from substantiate.agents.scout import SCOUT_NAME
from substantiate.domain.budget import Budget, Limits
from substantiate.domain.claims import Claim
from substantiate.domain.enums import VerificationStatus
from substantiate.domain.investigation import AgentName, Stage
from substantiate.orchestration.intake import trace_event
from substantiate.orchestration.state import (
    RETRY_ROUND,
    BudgetExhausted,
    InvestigationState,
    remaining,
    time_gate_expired,
)

# The Scout node runs the text routes (web, scholarly); see agents.scout.
SCOUT_NODE: Final = SCOUT_NAME
# The visual node runs the Reader's vision tool; the ablation route keeps the old name.
VISUAL_NODE: Final = "reader"
VISUAL_ROUTE: Final = "multimodal"
# A claim is open until verified. An insufficient claim is searched again only in the
# retry round (sufficiency rule, 1), so it is open in that round alone.
OPEN_STATUSES: Final = frozenset({VerificationStatus.PENDING})
RETRY_STATUSES: Final = OPEN_STATUSES | {VerificationStatus.INSUFFICIENT}
ASSESS_NODE: Final = "assess"


def workers_for(claim: Claim) -> tuple[str, ...]:
    # Every claim: a stored figure or table, or a web image, can substantiate any claim.
    return (SCOUT_NODE, VISUAL_NODE)


def open_claims(state: InvestigationState, round_number: int) -> list[Claim]:
    statuses = RETRY_STATUSES if round_number <= RETRY_ROUND else OPEN_STATUSES
    return [c for c in state.get("claims", []) if c.verification_status in statuses]


def plan_node(state: InvestigationState) -> dict[str, Any]:
    """Start a round: count it, reset new sources, list open claims. Spends nothing.

    Claims a person asked to search again (ADR 0018) join this round, with their hints.
    """
    round_number = state.get("iteration", 0) + 1
    open_ids = [str(c.id) for c in open_claims(state, round_number)]
    requested = list(state.get("search_requested", []))
    return {
        "iteration": round_number,
        # A round that searches nothing must not inherit the last round's new sources.
        "new_sources": 0,
        "searching": [claim_id for claim_id, _ in requested],
        "search_hints": {claim_id: hint for claim_id, hint in requested if hint},
        "search_requested": [],
        "trace": [
            trace_event(
                state,
                Stage.PLAN,
                {"round": round_number, "open_claims": open_ids},
                Decimal(0),
                agent=AgentName.ORCHESTRATOR,
            )
        ],
    }


def dispatch_claims(state: InvestigationState) -> list[Claim]:
    """Open claims, plus any claim a person asked to search again this round."""
    open_now = open_claims(state, state.get("iteration", 0))
    listed = {c.id for c in open_now}
    wanted = set(state.get("searching", []))
    extra = [
        c for c in state.get("claims", []) if c.id in wanted and c.id not in listed
    ]
    return [*open_now, *extra]


def dispatch_for(
    enabled: frozenset[str],
    weights: Mapping[str, int] | None = None,
) -> Callable[[InvestigationState], list[Send] | str]:
    """Conditional edge out of plan, sending only to the enabled workers.

    The ablation configurations (orchestration.ablation) disable workers; the full
    system enables all of them, see `dispatch`. `weights` counts the units of work
    behind a node (the Scout is one node with one unit per route), so each unit gets
    the same share as it did when every route was its own node.
    """

    weight = dict(weights or {})

    def route(state: InvestigationState) -> list[Send] | str:
        # Past the time gate no new search round starts: answer the evidence so far.
        if time_gate_expired(state, time.time()):
            return ASSESS_NODE
        claims = dispatch_claims(state)
        pairs = [
            (claim, worker)
            for claim in claims
            for worker in workers_for(claim)
            if worker in enabled
        ]
        if not pairs:
            return ASSESS_NODE
        units = [weight.get(worker, 1) for _, worker in pairs]
        try:
            unit = remaining(state, parts=sum(units))
        except BudgetExhausted:
            return ASSESS_NODE
        return [
            Send(
                worker,
                {
                    "investigation_id": state["investigation_id"],
                    "claim": claim,
                    "budget": _times(unit, count),
                    "hint": state.get("search_hints", {}).get(claim.id, ""),
                    "domains": state.get("domains", ()),
                    "deadline": state.get("gate_deadline"),
                    "reason": (
                        SearchReason.GAP
                        if claim.verification_status is VerificationStatus.INSUFFICIENT
                        else SearchReason.INITIAL
                    ),
                },
            )
            for (claim, worker), count in zip(pairs, units, strict=True)
        ]

    return route


def _times(budget: Budget, count: int) -> Budget:
    """A share of `count` units: each limit multiplied. Count 1 is the share itself."""
    if count == 1:
        return budget
    limits = budget.limits
    return Budget(
        limits=Limits(
            max_tokens=limits.max_tokens * count,
            max_cost_usd=limits.max_cost_usd * count,
            max_calls=limits.max_calls * count,
            max_seconds=limits.max_seconds * count,
        )
    )


ALL_WORKERS: Final = frozenset({SCOUT_NODE, VISUAL_NODE})

# Conditional edge out of plan for the full system (see dispatch_for).
dispatch = dispatch_for(ALL_WORKERS)
