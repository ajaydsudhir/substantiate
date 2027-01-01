"""Worker nodes and the verify node: retrieve and ingest in parallel, then verify.

A worker node runs one worker for one claim with the budget share from dispatch.
It catches its own failures and returns them as a gap, so one failed worker does
not end the round (ADR 0009). The verify node runs once after all workers of a
round finish. It checks each new (claim, evidence) pair with the escalation
cascade, records each source's facts for the assess node, then sets each claim's
status from every relationship recorded for it.

A claim's status is the first rule that applies:
  contradicted  an independent work contradicts it (supporting works are not enough)
  supported     a verdict says it is supported
  partially     a verdict says part of it is supported
  insufficient  verdicts exist, none supports it
  pending       no verdict yet
"""

from collections.abc import Callable, Mapping, Sequence
from decimal import Decimal
from typing import Any, Final
from uuid import UUID

import structlog

from substantiate.agents.interfaces import (
    SearchReason,
    VisualCandidate,
    Worker,
    WorkerTask,
)
from substantiate.domain.budget import Budget, BudgetExceeded, Usage
from substantiate.domain.claims import Claim, EvidenceRelationship
from substantiate.domain.enums import (
    Modality,
    RelationshipType,
    SourceTier,
    VerificationMethod,
    VerificationStatus,
)
from substantiate.domain.evidence import Evidence
from substantiate.domain.investigation import AgentName, Stage
from substantiate.domain.tiering import assign_tier
from substantiate.llm.types import LLMClient, LLMError
from substantiate.orchestration.assess import SUPPORTING
from substantiate.orchestration.intake import Node, trace_event
from substantiate.orchestration.state import (
    BudgetExhausted,
    InvestigationState,
    SourceFacts,
    question_ids,
    remaining,
)
from substantiate.verification.acceptance import Judged, claim_status
from substantiate.verification.cascade import verify_with_cascade
from substantiate.verification.numeric import check_numbers
from substantiate.verification.relationship import VerificationFailed

log = structlog.get_logger()

# Loads evidence and the facts of its source by id. Missing ids are left out.
EvidenceLoader = Callable[[Sequence[UUID]], Mapping[UUID, tuple[Evidence, SourceFacts]]]
VisualFor = Callable[[Claim], tuple[VisualCandidate, ...]]
PayloadNode = Callable[[dict[str, Any]], dict[str, Any]]


def _spent_before_failure(error: Exception, share: Budget) -> Usage:
    """Money a worker spent before it failed. Only gateway errors carry it, so a
    failure outside the gateway counts as no spend."""
    if isinstance(error, (LLMError, BudgetExceeded)) and error.budget is not None:
        return error.budget.spent.since(share.spent)
    return Usage()


def worker_node(
    worker: Worker,
    *,
    visual_for: VisualFor | None = None,
    reason: SearchReason | None = None,
) -> PayloadNode:
    """Node for one worker. Its payload comes from dispatch (`Send`).

    `reason` fixes the search reason for every task of this node (refresh and
    conflict nodes); when None, the reason comes from the payload (dispatch).
    """

    def node(payload: dict[str, Any]) -> dict[str, Any]:
        claim: Claim = payload["claim"]
        share = payload["budget"]  # this worker's share; it spends only from it
        hint = payload.get("hint", "")
        task = WorkerTask(
            investigation_id=payload["investigation_id"],
            claim_id=claim.id,
            query=f"{claim.text} {hint}".strip() if hint else claim.text,
            visual_candidates=visual_for(claim) if visual_for else (),
            reason=reason or payload.get("reason", SearchReason.INITIAL),
            domains=tuple(payload.get("domains", ())),
            deadline=payload.get("deadline"),
        )
        try:
            run = worker.run(task, budget=share)
        except Exception as error:  # a failed worker must not end the round
            # Type name only: the message can carry URLs or keys.
            log.warning(
                "worker_failed", worker=worker.name, error_type=type(error).__name__
            )
            return {
                "gaps": [f"{worker.name} failed for claim {claim.id}"],
                "spent": _spent_before_failure(error, share),
            }
        return {
            "bundles": [run.bundle],
            "findings": list(run.findings),
            "gaps": list(run.gaps),
            "spent": run.budget.spent,
            "retrieved": [(claim.id, eid) for eid in run.bundle.evidence_ids],
            "stored": list(run.stored),
        }

    return node


def _judged(rel: EvidenceRelationship, facts: SourceFacts | None) -> Judged:
    """A verdict with its source. An unknown source is primary (see Judged)."""
    if facts is None:
        return Judged(rel, f"unknown:{rel.evidence_id}", SourceTier.PRIMARY)
    return Judged(rel, facts.origin, assign_tier(facts.source_type, facts.origin).tier)


def settle_claims(
    claims: Sequence[Claim],
    relationships: Sequence[EvidenceRelationship],
    loaded: Mapping[UUID, tuple[Evidence, SourceFacts]],
    frozen: frozenset[UUID] = frozenset(),
) -> list[Claim]:
    """Set each claim's status from its verdicts. Claims in `frozen` keep theirs
    (questions: only extraction makes them addressed)."""
    facts_of = {eid: facts for eid, (_, facts) in loaded.items()}
    updated: list[Claim] = []
    for claim in claims:
        if claim.id in frozen:
            updated.append(claim)
            continue
        judged = [
            _judged(rel, facts_of.get(rel.evidence_id))
            for rel in relationships
            if rel.claim_id == claim.id
        ]
        status = claim_status(judged) if judged else claim.verification_status
        updated.append(claim.model_copy(update={"verification_status": status}))
    return updated


def _unverified_round(
    state: InvestigationState,
    claims: Sequence[Claim],
    existing: Sequence[EvidenceRelationship],
    loaded: Mapping[UUID, tuple[Evidence, SourceFacts]],
) -> dict[str, Any]:
    """Workers used the whole budget: nothing is checked, claims keep their verdicts."""
    return {
        "claims": settle_claims(claims, existing, loaded, question_ids(state)),
        "new_sources": 0,
        "gaps": ["verification skipped: budget exhausted"],
        "trace": [
            trace_event(
                state,
                Stage.VERIFY,
                {"verified": 0, "gaps": 1},
                Decimal(0),
                agent=AgentName.VERIFIER,
            )
        ],
    }


def _table_number_gap(
    claim: Claim, evidence: Evidence, relationship: EvidenceRelationship
) -> list[str]:
    """A supporting table must hold every number the claim states (rule, no verdict).

    The verdict stays as the model gave it. The answer lists the numbers the table
    does not show, so the reader can check them.
    """
    if (
        relationship.verification_status not in SUPPORTING
        or evidence.modality is not Modality.TABLE
    ):
        return []
    missing = check_numbers(claim.text, [evidence.content]).unmatched
    if not missing:
        return []
    return [f"numbers not found in table: {', '.join(str(n) for n in missing)}"]


def verify_node(client: LLMClient, load: EvidenceLoader) -> Node:
    def node(state: InvestigationState) -> dict[str, Any]:
        claims = list(state.get("claims", []))
        existing = list(state.get("relationships", []))
        known = state.get("sources", {})
        # A dropped passage is settled: it is never judged again (ADR 0018).
        checked = {(r.claim_id, r.evidence_id) for r in existing} | set(
            state.get("dropped", [])
        )
        arrived = [
            pair
            for pair in dict.fromkeys(state.get("retrieved", []))
            if pair not in checked
        ]
        # Question passages are judged by the extract node, not here (step 251).
        questions = question_ids(state)
        pending = [pair for pair in arrived if pair[0] not in questions]
        # Stored passages first: the per-claim cap then never leaves them unchecked
        # while live results are checked. The sort is stable within each group.
        stored = set(state.get("stored", []))
        pending.sort(key=lambda pair: pair[1] not in stored)

        loaded = load(
            list({eid for _, eid in arrived} | {r.evidence_id for r in existing})
        )
        by_claim = {claim.id: claim for claim in claims}
        try:
            budget = remaining(state)
        except BudgetExhausted:
            return _unverified_round(state, claims, existing, loaded)
        gaps: list[str] = []
        new: list[EvidenceRelationship] = []
        chosen, left_out = _capped(pending)
        gaps.extend(
            f"{count} passages for claim {claim_id} not verified this round "
            f"(limit {MAX_PAIRS_PER_CLAIM} per round)"
            for claim_id, count in left_out.items()
        )
        for claim_id, evidence_id in chosen:
            claim = by_claim.get(claim_id)
            if claim is None or evidence_id not in loaded:
                gaps.append(f"evidence {evidence_id} not found for verification")
                continue
            evidence, _ = loaded[evidence_id]
            try:
                result = verify_with_cascade(
                    claim, evidence, client=client, budget=budget
                )
            except VerificationFailed as failed:
                budget = failed.budget
                gaps.append(f"no verdict for claim {claim_id}")
                continue
            except BudgetExceeded as error:
                budget = error.budget or budget
                gaps.append("verification stopped: budget exhausted")
                break
            budget = result.budget
            new.append(result.relationship)
            gaps.extend(_table_number_gap(claim, evidence, result.relationship))

        updated = settle_claims(claims, existing + new, loaded, questions)
        fresh = {eid for _, eid in arrived if eid in loaded and eid not in known}
        return {
            "claims": updated,
            "relationships": new,
            "sources": {eid: facts for eid, (_, facts) in loaded.items()},
            "new_sources": len(fresh),
            "unverified": sum(left_out.values()),
            "gaps": gaps,
            "spent": budget.spent,
            "trace": [
                trace_event(
                    state,
                    Stage.VERIFY,
                    {"verified": len(new), "gaps": len(gaps)},
                    budget.spent.cost_usd,
                    agent=AgentName.VERIFIER,
                )
            ],
        }

    return node


ACCEPT_EXPLANATION = "ablation without verifier: retrieved evidence counted as support"
# Each (claim, passage) check costs about two model calls. Capping the checks per claim
# per round keeps one claim from using the investigation's call limit, so the refresh
# search and later rounds still have budget. Unchecked passages stay pending: a later
# round checks the next ones, and the gap says how many were left out.
MAX_PAIRS_PER_CLAIM: Final = 10


def _capped(
    pending: Sequence[tuple[UUID, UUID]],
) -> tuple[list[tuple[UUID, UUID]], dict[UUID, int]]:
    """The first MAX_PAIRS_PER_CLAIM pairs of each claim, and the count left out."""
    taken: dict[UUID, int] = {}
    left_out: dict[UUID, int] = {}
    chosen: list[tuple[UUID, UUID]] = []
    for claim_id, evidence_id in pending:
        if taken.get(claim_id, 0) < MAX_PAIRS_PER_CLAIM:
            taken[claim_id] = taken.get(claim_id, 0) + 1
            chosen.append((claim_id, evidence_id))
        else:
            left_out[claim_id] = left_out.get(claim_id, 0) + 1
    return chosen, left_out


def accept_node(load: EvidenceLoader) -> Node:
    """Ablation with the verifier removed: no model judges the evidence.

    Each new (claim, evidence) pair becomes a supporting relationship with the
    method RULE, so the record shows that no verdict was made. Claims are then
    settled exactly as in verify_node. Used only by the ablation configurations.
    """

    def node(state: InvestigationState) -> dict[str, Any]:
        claims = list(state.get("claims", []))
        existing = list(state.get("relationships", []))
        known = state.get("sources", {})
        # A dropped passage is settled: it is never judged again (ADR 0018).
        checked = {(r.claim_id, r.evidence_id) for r in existing} | set(
            state.get("dropped", [])
        )
        arrived = [
            pair
            for pair in dict.fromkeys(state.get("retrieved", []))
            if pair not in checked
        ]
        questions = question_ids(state)
        pending = [pair for pair in arrived if pair[0] not in questions]
        loaded = load(
            list({eid for _, eid in arrived} | {r.evidence_id for r in existing})
        )
        known_claims = {claim.id for claim in claims}
        gaps: list[str] = []
        new: list[EvidenceRelationship] = []
        for claim_id, evidence_id in pending:
            if claim_id not in known_claims or evidence_id not in loaded:
                gaps.append(f"evidence {evidence_id} not found for verification")
                continue
            new.append(
                EvidenceRelationship(
                    claim_id=claim_id,
                    evidence_id=evidence_id,
                    relationship_type=RelationshipType.SUPPORTS,
                    explanation=ACCEPT_EXPLANATION,
                    verification_method=VerificationMethod.RULE,
                    verification_status=VerificationStatus.SUPPORTED,
                )
            )
        fresh = {eid for _, eid in arrived if eid in loaded and eid not in known}
        return {
            "claims": settle_claims(claims, existing + new, loaded, questions),
            "relationships": new,
            "sources": {eid: facts for eid, (_, facts) in loaded.items()},
            "new_sources": len(fresh),
            "gaps": gaps,
            "trace": [
                trace_event(
                    state,
                    Stage.VERIFY,
                    {"verified": len(new), "gaps": len(gaps), "method": "rule"},
                    Decimal(0),
                    agent=AgentName.VERIFIER,
                )
            ],
        }

    return node
