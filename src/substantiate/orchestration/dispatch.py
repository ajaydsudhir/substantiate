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

from collections.abc import Callable
from decimal import Decimal
from typing import Any, Final

from langgraph.types import Send

from substantiate.domain.claims import Claim
from substantiate.domain.enums import Modality, VerificationStatus
from substantiate.domain.investigation import Stage
from substantiate.orchestration.intake import trace_event
from substantiate.orchestration.state import (
    RETRY_ROUND,
    BudgetExhausted,
    InvestigationState,
    remaining,
)

TEXT_WORKERS: Final = ("web", "scholarly")
VISUAL_WORKER: Final = "multimodal"
VISUAL_MODALITIES: Final = frozenset({Modality.TABLE, Modality.FIGURE, Modality.CHART})
# A claim is open until verified. An insufficient claim is searched again only in the
# retry round (sufficiency rule, 1), so it is open in that round alone.
OPEN_STATUSES: Final = frozenset({VerificationStatus.PENDING})
RETRY_STATUSES: Final = OPEN_STATUSES | {VerificationStatus.INSUFFICIENT}
ASSESS_NODE: Final = "assess"


def workers_for(claim: Claim) -> tuple[str, ...]:
    if claim.required_evidence.modalities & VISUAL_MODALITIES:
        return (*TEXT_WORKERS, VISUAL_WORKER)
    return TEXT_WORKERS


def open_claims(state: InvestigationState, round_number: int) -> list[Claim]:
    statuses = RETRY_STATUSES if round_number <= RETRY_ROUND else OPEN_STATUSES
    return [c for c in state.get("claims", []) if c.verification_status in statuses]


def plan_node(state: InvestigationState) -> dict[str, Any]:
    """Start a round: count it, reset new sources, list open claims. Spends nothing."""
    round_number = state.get("iteration", 0) + 1
    open_ids = [str(c.id) for c in open_claims(state, round_number)]
    return {
        "iteration": round_number,
        # A round that searches nothing must not inherit the last round's new sources.
        "new_sources": 0,
        "trace": [
            trace_event(
                state,
                Stage.PLAN,
                {"round": round_number, "open_claims": open_ids},
                Decimal(0),
            )
        ],
    }


def dispatch_for(
    enabled: frozenset[str],
) -> Callable[[InvestigationState], list[Send] | str]:
    """Conditional edge out of plan, sending only to the enabled workers.

    The ablation configurations (orchestration.ablation) disable workers; the full
    system enables all of them, see `dispatch`.
    """

    def route(state: InvestigationState) -> list[Send] | str:
        claims = open_claims(state, state.get("iteration", 0))
        pairs = [
            (claim, worker)
            for claim in claims
            for worker in workers_for(claim)
            if worker in enabled
        ]
        if not pairs:
            return ASSESS_NODE
        try:
            share = remaining(state, parts=len(pairs))
        except BudgetExhausted:
            return ASSESS_NODE
        return [
            Send(
                worker,
                {
                    "investigation_id": state["investigation_id"],
                    "claim": claim,
                    "budget": share,
                },
            )
            for claim, worker in pairs
        ]

    return route


ALL_WORKERS: Final = frozenset({*TEXT_WORKERS, VISUAL_WORKER})

# Conditional edge out of plan for the full system (see dispatch_for).
dispatch = dispatch_for(ALL_WORKERS)
