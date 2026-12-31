"""Extract node: turn each question's retrieved passages into accepted claims.

It runs after verify in every round. For each question that is still unaddressed and
has passages not yet judged, it calls the extraction step (verification.extraction).
Candidates that are supported (or kept as a conflict) replace their question in the
claim list, and the question's id maps to them in `answers`. A question with no
candidate stays pending, so assess reports it as a gap and dispatch searches again.

Only claims written from retrieved passages reach the answer (ADR 0017).
"""

from collections.abc import Callable
from typing import Any
from uuid import UUID

from substantiate.domain.enums import SourceTier
from substantiate.domain.investigation import AgentName, Stage
from substantiate.domain.tiering import assign_tier
from substantiate.llm.types import LLMClient
from substantiate.orchestration.assess import SUPPORTING
from substantiate.orchestration.intake import Node, trace_event
from substantiate.orchestration.state import (
    BudgetExhausted,
    InvestigationState,
    remaining,
)
from substantiate.orchestration.work import EvidenceLoader, settle_claims
from substantiate.verification.extraction import extract_claims


def source_lookup(
    state: InvestigationState,
) -> Callable[[UUID], tuple[str, SourceTier]]:
    """Origin and tier of each evidence's source. A passage with no known source gets
    its own origin and counts as primary: a conflict with it stays a contradiction."""
    sources = state.get("sources", {})

    def source_of(evidence_id: UUID) -> tuple[str, SourceTier]:
        facts = sources.get(evidence_id)
        if facts is None:
            return f"unknown:{evidence_id}", SourceTier.PRIMARY
        return facts.origin, assign_tier(facts.source_type, facts.origin).tier

    return source_of


def extract_node(
    client: LLMClient, load: EvidenceLoader, *, judge: bool = True
) -> Node:
    def node(state: InvestigationState) -> dict[str, Any]:
        claims = list(state.get("claims", []))
        listed = {claim.id for claim in claims}
        judged = set(state.get("extracted_pairs", []))
        retrieved = list(dict.fromkeys(state.get("retrieved", [])))

        # Only unaddressed questions (still in the claim list) with passages not yet
        # judged: retrieved this run, or reused from an earlier run of the session.
        reused = [
            (rel.claim_id, rel.evidence_id)
            for rel in state.get("relationships", [])
            if rel.verification_status in SUPPORTING
        ]
        work: dict[UUID, list[UUID]] = {}
        for question in state.get("questions", []):
            if question.id not in listed:
                continue
            pairs = dict.fromkeys(
                pair for pair in [*retrieved, *reused] if pair[0] == question.id
            )
            ids = [
                evidence_id
                for _, evidence_id in pairs
                if (question.id, evidence_id) not in judged
            ]
            if ids:
                work[question.id] = ids
        if not work:
            return {}

        try:
            budget = remaining(state)
        except BudgetExhausted:
            return {"gaps": ["extraction skipped: budget used up"]}

        loaded = load(list({eid for ids in work.values() for eid in ids}))
        removed: set[UUID] = set()
        new_claims = []
        answers: dict[UUID, list[UUID]] = {}
        relationships = []
        gaps: list[str] = []
        judged_now: list[tuple[UUID, UUID]] = []
        for question in state.get("questions", []):
            if question.id not in work:
                continue
            ids = work[question.id]
            judged_now.extend((question.id, eid) for eid in ids)
            passages = [loaded[eid][0] for eid in ids if eid in loaded]
            if not passages:
                gaps.append(f"no passage text found for question {question.id}")
                continue
            result = extract_claims(
                question,
                passages,
                client=client,
                budget=budget,
                judge=judge,
                source_of=source_lookup(state),
            )
            budget = result.budget
            gaps.extend(result.gaps)
            relationships.extend(result.relationships)
            if result.claims:
                removed.add(question.id)
                new_claims.extend(result.claims)
                answers[question.id] = [claim.id for claim in result.claims]

        # Status from the verdicts and their independent origins, as verify does, so a
        # contradiction from the same work as its support does not count as a conflict.
        new_claims = settle_claims(new_claims, relationships, loaded)
        return {
            "claims": [c for c in claims if c.id not in removed] + new_claims,
            "answers": answers,
            "extracted_pairs": judged_now,
            "relationships": relationships,
            "gaps": gaps,
            "spent": budget.spent,
            "trace": [
                trace_event(
                    state,
                    Stage.EXTRACT,
                    {
                        "questions": len(work),
                        "claims": len(new_claims),
                        "gaps": len(gaps),
                    },
                    budget.spent.cost_usd,
                    agent=AgentName.WRITER,
                )
            ],
        }

    return node
