"""Follow-up search: one bounded search per stale claim, for newer or more sources.

The assess node marks a claim stale when its newest supporting source is older than
MAX_EVIDENCE_AGE_DAYS, or when a supported claim has fewer independent sources than it
requires (step 232). The refresh node runs the web worker once for each stale claim,
then records the claim in `refreshed`, so the loop cannot return to it. The next
verify and assess rounds then judge the new sources. A claim that cannot be searched
(budget used up, or the worker fails) is recorded as a gap and still marked refreshed.

Old evidence with a disclosed age is still accepted by the sufficiency rule, so this
step only looks for newer sources. It does not change what counts as sufficient.
"""

from decimal import Decimal
from typing import Any
from uuid import UUID

from substantiate.agents.interfaces import SearchReason, Worker
from substantiate.domain.budget import Usage
from substantiate.domain.claims import Claim
from substantiate.domain.investigation import AgentName, Stage
from substantiate.orchestration.assess import AWAITING_REVIEW, REVIEW_NODE
from substantiate.orchestration.contradiction import route_after_investigation_check
from substantiate.orchestration.intake import Node, trace_event
from substantiate.orchestration.state import (
    BudgetExhausted,
    InvestigationState,
    remaining,
)
from substantiate.orchestration.work import worker_node

REFRESH_NODE = "refresh"


def stale_claims(state: InvestigationState) -> list[Claim]:
    stale = set(state.get("stale", []))
    done = set(state.get("refreshed", []))
    return [
        claim
        for claim in state.get("claims", [])
        if claim.id in stale and claim.id not in done
    ]


def refresh_node(worker: Worker) -> Node:
    """Run `worker` once for each stale claim not yet refreshed."""
    run_worker = worker_node(worker, reason=SearchReason.STALE)

    def node(state: InvestigationState) -> dict[str, Any]:
        claims = stale_claims(state)
        if not claims:
            return {}
        claim_ids: list[UUID] = [claim.id for claim in claims]
        try:
            share = remaining(state, parts=len(claims))
        except BudgetExhausted:
            gaps = [f"outdated evidence not refreshed for claim {c}" for c in claim_ids]
            return {
                "gaps": gaps,
                "refreshed": claim_ids,
                "trace": [
                    trace_event(
                        state,
                        Stage.REFRESH,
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
            "refreshed": claim_ids,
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
                Stage.REFRESH,
                {"claims": [str(c) for c in claim_ids], "searched": True},
                update["spent"].cost_usd,
                agent=AgentName.SCOUT,
            )
        ]
        return update

    return node


def route_after_followups(state: InvestigationState) -> str:
    """Conditional edge out of assess: review, refresh stale claims, then the rest."""
    if state.get("outcome") == AWAITING_REVIEW:
        return REVIEW_NODE
    if stale_claims(state):
        return REFRESH_NODE
    return route_after_investigation_check(state)
