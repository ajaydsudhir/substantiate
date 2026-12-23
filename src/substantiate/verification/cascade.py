"""Escalation cascade: cheap verdicts first, strong tier only on disagreement.

Two cheap verdicts are taken for each pair, one with the claim first and one
with the evidence first. If they agree on the relationship type, the cheap
verdict stands. If they disagree, or a cheap round yields no valid verdict, the
pair goes to the strong tier once. The strong verdict is then final.

This is a consistency check, not a calibrated confidence. Agreement between two
orderings of one model can be wrong too; commit 139 measures the cascade against
labels. Escalation rate and cost are reported so the saving is visible.
"""

from dataclasses import dataclass

from substantiate.domain.budget import Budget
from substantiate.domain.claims import Claim, EvidenceRelationship
from substantiate.domain.evidence import Evidence
from substantiate.llm.types import LLMClient, Tier
from substantiate.verification.relationship import VerificationFailed, verify_pair


@dataclass(frozen=True)
class CascadeResult:
    relationship: EvidenceRelationship
    budget: Budget
    escalated: bool


def verify_with_cascade(
    claim: Claim,
    evidence: Evidence,
    *,
    client: LLMClient,
    budget: Budget,
) -> CascadeResult:
    """Return the cheap verdict if both cheap orderings agree, else the strong one."""
    cheap_types = []
    cheap_verdict: EvidenceRelationship | None = None
    for evidence_first in (False, True):
        try:
            relationship, budget = verify_pair(
                claim,
                evidence,
                client=client,
                budget=budget,
                tier=Tier.CHEAP,
                evidence_first=evidence_first,
            )
        except VerificationFailed as failed:
            # A failed cheap round counts as disagreement: escalate. Its cost stays.
            budget = failed.budget
            cheap_types.append(None)
            continue
        cheap_types.append(relationship.relationship_type)
        if cheap_verdict is None:  # keep the claim-first verdict as the canonical one
            cheap_verdict = relationship

    if cheap_verdict is not None and len(set(cheap_types)) == 1:
        return CascadeResult(relationship=cheap_verdict, budget=budget, escalated=False)

    strong, budget = verify_pair(
        claim,
        evidence,
        client=client,
        budget=budget,
        tier=Tier.STRONG,
    )
    return CascadeResult(relationship=strong, budget=budget, escalated=True)
