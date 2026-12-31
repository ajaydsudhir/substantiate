"""Apply a person's decisions to a paused run (ADR 0018). Pure: no I/O, no model calls.

The result is the run state the graph resumes from. Every decision is checked against
the pending request first. The verifier's labels are never changed here: a selection
only queues a passage for judging, and a drop only removes a passage from the claim.
"""

from collections.abc import Sequence
from datetime import datetime
from decimal import Decimal
from typing import Any, cast
from uuid import UUID

from substantiate.domain.investigation import AgentName, Stage
from substantiate.domain.review import (
    ConfirmClaim,
    DropEvidence,
    RequestSearch,
    ReviewAction,
    SelectEvidence,
)
from substantiate.orchestration.intake import trace_event
from substantiate.orchestration.state import InvestigationState, question_ids

ACTOR = "human"
MAX_ACTIONS = 10


class DecisionRefused(Exception):
    """The run state does not allow this decision. The message is safe to show."""


def apply_decision(
    state: InvestigationState,
    actions: Sequence[ReviewAction],
    *,
    session_id: UUID,
    at: datetime,
    search_limit: int,
) -> InvestigationState:
    """The state to resume from, with the decision applied and traced.

    Refuses (DecisionRefused) when the run is not waiting, an action names something
    the run does not have, or the search limit would be passed.
    """
    request = state.get("review_request")
    if request is None:
        raise DecisionRefused("the run is not waiting for a review")
    if not 1 <= len(actions) <= MAX_ACTIONS:
        raise DecisionRefused(f"send 1 to {MAX_ACTIONS} actions")

    claim_ids = {claim.id for claim in state.get("claims", [])}
    questions = question_ids(state)
    candidates = {candidate.evidence_id for candidate in request.candidates}
    judged = {(rel.claim_id, rel.evidence_id) for rel in state.get("relationships", [])}

    retrieved: list[tuple[UUID, UUID]] = []
    dropped: list[tuple[UUID, UUID]] = []
    confirmed: list[UUID] = []
    search: list[tuple[UUID, str]] = []
    for action in actions:
        if isinstance(action, (SelectEvidence, DropEvidence)):
            if request.claim_id is None or action.claim_id != request.claim_id:
                raise DecisionRefused(
                    "evidence can only be chosen for the claim under review"
                )
            if action.evidence_id not in candidates:
                raise DecisionRefused("evidence id is not a candidate of this run")
            pair = (action.claim_id, action.evidence_id)
            if isinstance(action, DropEvidence):
                dropped.append(pair)
            elif pair not in judged:
                retrieved.append(pair)
        elif isinstance(action, ConfirmClaim):
            _check_claim(action.claim_id, claim_ids)
            if action.claim_id in questions:
                raise DecisionRefused("an open question cannot be confirmed; search it")
            confirmed.append(action.claim_id)
        elif isinstance(action, RequestSearch):
            _check_claim(action.claim_id, claim_ids)
            search.append((action.claim_id, (action.hint or "").strip()))

    searches_so_far = state.get("review_searches", 0)
    if searches_so_far + len(search) > search_limit:
        raise DecisionRefused("the review search limit is reached for this run")

    dropped_pairs = set(dropped)
    updated: dict[str, Any] = dict(state)
    updated["relationships"] = [
        rel
        for rel in state.get("relationships", [])
        if (rel.claim_id, rel.evidence_id) not in dropped_pairs
    ]
    # The list keys are add-reducers, so the saved entries are kept and these appended.
    updated["retrieved"] = [*state.get("retrieved", []), *retrieved]
    updated["dropped"] = [*state.get("dropped", []), *dropped]
    updated["confirmed"] = [*state.get("confirmed", []), *confirmed]
    updated["reviewed"] = [*state.get("reviewed", []), request.key]
    updated["search_requested"] = search
    updated["review_searches"] = searches_so_far + len(search)
    if updated["review_searches"] >= search_limit:
        # No search is left, so later points would only ask again: the run ends.
        updated["review_enabled"] = False
    updated["review_request"] = None
    # Verify also re-settles every claim's status from its remaining verdicts. A drop
    # or a queued passage therefore resumes there; it spends nothing when nothing waits.
    if search:
        updated["resume_at"] = "plan"
    elif retrieved or dropped:
        updated["resume_at"] = "verify"
    else:
        updated["resume_at"] = "assess"
    updated["trace"] = [
        *state.get("trace", []),
        trace_event(
            state,
            Stage.REVIEW,
            {
                "actor": ACTOR,
                "session_id": str(session_id),
                "at": at.isoformat(),
                "resolves": request.key,
                "actions": [action.model_dump(mode="json") for action in actions],
            },
            Decimal(0),
            agent=AgentName.REVIEWER,
        ),
    ]
    return cast(InvestigationState, updated)


def _check_claim(claim_id: UUID, claim_ids: set[UUID]) -> None:
    if claim_id not in claim_ids:
        raise DecisionRefused("claim id is not part of this run")
