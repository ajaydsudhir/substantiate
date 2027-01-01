"""Contradiction investigation: one bounded search for each contradicted claim.

A claim is contradicted when an independent work disagrees with it (work.claim_status).
The investigate node runs the web worker once for each such claim before the answer.
Each claim is searched once: its id goes into `investigated`, so the loop cannot
return to it. A claim that cannot be searched (budget used up, or the worker fails)
is recorded as a gap and still marked as investigated, for the same reason.

The route goes here before the answer even when the round stalled, because an
answer must not hide an unchecked contradiction.
"""

import time
from decimal import Decimal
from typing import Any

from substantiate.agents.interfaces import SearchReason, Worker
from substantiate.domain.budget import Usage
from substantiate.domain.claims import Claim
from substantiate.domain.enums import VerificationStatus
from substantiate.domain.investigation import AgentName, Stage
from substantiate.orchestration.assess import route_after_assess
from substantiate.orchestration.intake import Node, trace_event
from substantiate.orchestration.state import (
    BudgetExhausted,
    InvestigationState,
    remaining,
    time_gate_expired,
)
from substantiate.orchestration.work import worker_node

INVESTIGATE_NODE = "investigate"


def uninvestigated_contradictions(state: InvestigationState) -> list[Claim]:
    done = set(state.get("investigated", []))
    return [
        claim
        for claim in state.get("claims", [])
        if claim.verification_status is VerificationStatus.CONTRADICTED
        and claim.id not in done
    ]


def investigate_node(worker: Worker) -> Node:
    """Run `worker` once for each contradicted claim not yet investigated."""
    run_worker = worker_node(worker, reason=SearchReason.CONFLICT)

    def node(state: InvestigationState) -> dict[str, Any]:
        claims = uninvestigated_contradictions(state)
        if not claims:
            return {}
        claim_ids = [claim.id for claim in claims]
        try:
            share = remaining(state, parts=len(claims))
        except BudgetExhausted:
            gaps = [f"contradiction not investigated for claim {c}" for c in claim_ids]
            return {
                "gaps": gaps,
                "investigated": claim_ids,
                "trace": [
                    trace_event(
                        state,
                        Stage.INVESTIGATE,
                        {"claims": [str(c) for c in claim_ids], "searched": False},
                        Decimal(0),
                        agent=AgentName.ORCHESTRATOR,
                    )
                ],
            }

        update: dict[str, Any] = {
            "bundles": [],
            "findings": [],
            "gaps": [],
            "retrieved": [],
            "spent": Usage(),
            "investigated": claim_ids,
        }
        for claim in claims:
            part = run_worker(
                {
                    "investigation_id": state["investigation_id"],
                    "claim": claim,
                    "budget": share,
                }
            )
            for key in ("bundles", "findings", "gaps", "retrieved"):
                update[key].extend(part.get(key, []))
            update["spent"] = update["spent"] + part.get("spent", Usage())
        update["trace"] = [
            trace_event(
                state,
                Stage.INVESTIGATE,
                {"claims": [str(c) for c in claim_ids], "searched": True},
                update["spent"].cost_usd,
                agent=AgentName.SCOUT,
            )
        ]
        return update

    return node


def route_after_investigation_check(state: InvestigationState) -> str:
    """Conditional edge out of assess: investigate first, then the usual route."""
    # Past the time gate the contradictions stay as they are: the answer marks them.
    if time_gate_expired(state, time.time()):
        return route_after_assess(state)
    if uninvestigated_contradictions(state):
        return INVESTIGATE_NODE
    return route_after_assess(state)
