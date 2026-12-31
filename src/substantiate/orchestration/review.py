"""Review node: the run stops here, paused for a person (ADR 0018).

Assess sets the outcome to `awaiting_review` and the request into state. This node
records the pause in the trace and ends the graph. While paused, no worker or model
call runs, because nothing follows this node in the graph.
"""

from decimal import Decimal
from typing import Any

from substantiate.domain.investigation import AgentName, Stage
from substantiate.orchestration.intake import Node, trace_event
from substantiate.orchestration.state import InvestigationState


def review_node() -> Node:
    def node(state: InvestigationState) -> dict[str, Any]:
        request = state.get("review_request")
        decision = (
            {"key": request.key, "reason": request.reason.value} if request else {}
        )
        return {
            "trace": [
                trace_event(
                    state, Stage.REVIEW, decision, Decimal(0), agent=AgentName.REVIEWER
                )
            ],
        }

    return node
