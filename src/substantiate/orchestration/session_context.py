"""Follow-up context: reuse the verdicts this session already has for the same claims.

A claim is matched to an earlier claim by its text, after whitespace and case are
folded. No fuzzy match: two claims that differ in wording are checked again. A matched
claim gets copies of the earlier verdicts under its own id. Verify then skips those
(claim, evidence) pairs, dispatch does not search a claim that is already supported,
and the assess node sees the sources of the reused evidence. A claim gets one copy
per evidence item: the first earlier verdict for it, even if several runs stored one.
"""

from collections.abc import Sequence
from decimal import Decimal
from typing import Any
from uuid import UUID

from substantiate.domain.claims import EvidenceRelationship
from substantiate.domain.investigation import AgentName, Stage
from substantiate.orchestration.intake import Node, trace_event
from substantiate.orchestration.state import InvestigationState, question_ids
from substantiate.orchestration.work import EvidenceLoader, settle_claims


def normalise_claim_text(text: str) -> str:
    return " ".join(text.split()).casefold()


def reuse_node(
    prior: Sequence[tuple[str, EvidenceRelationship]],
    load: EvidenceLoader,
    *,
    settle: bool = True,
) -> Node:
    """Node after decompose: copy earlier verdicts onto claims with the same text.

    With `settle=False` the earlier evidence is kept but the claims keep their
    status. A follow-up run uses this, so its workers still search every claim;
    verify then settles each claim from all its evidence.
    """
    by_text: dict[str, list[EvidenceRelationship]] = {}
    for text, relationship in prior:
        by_text.setdefault(normalise_claim_text(text), []).append(relationship)

    def node(state: InvestigationState) -> dict[str, Any]:
        claims = list(state.get("claims", []))
        reused: list[EvidenceRelationship] = []
        seen: set[tuple[UUID, UUID]] = set()
        for claim in claims:
            for relationship in by_text.get(normalise_claim_text(claim.text), []):
                key = (claim.id, relationship.evidence_id)
                if key in seen:
                    continue
                seen.add(key)
                reused.append(relationship.model_copy(update={"claim_id": claim.id}))
        if not reused:
            return {}
        loaded = load(list({rel.evidence_id for rel in reused}))
        update: dict[str, Any] = {
            "relationships": reused,
            "sources": {eid: facts for eid, (_, facts) in loaded.items()},
            "trace": [
                trace_event(
                    state,
                    Stage.RETRIEVE,
                    {"reused_verdicts": len(reused)},
                    Decimal(0),
                    agent=AgentName.ORCHESTRATOR,
                )
            ],
        }
        if settle:
            update["claims"] = settle_claims(
                claims, reused, loaded, question_ids(state)
            )
        return update

    return node
