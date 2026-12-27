from enum import StrEnum
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from substantiate.domain.enums import VerificationStatus
from substantiate.domain.temporal import TemporalAssessment, TemporalStatus


class _Model(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class Outcome(StrEnum):
    SUFFICIENT = "sufficient"  # answer with full confidence in the evidence
    STALLED = "stalled"  # stop anyway: answer is marked qualified
    CONTINUE = "continue"  # plan more work


class ClaimState(_Model):
    claim_id: UUID
    status: VerificationStatus
    retried: bool = False
    corroborating_sources: int = Field(default=0, ge=0)
    required_sources: int = Field(default=1, ge=1)
    required_modalities_found: bool = True
    contradiction_explained: bool = False
    investigation_attempted: bool = False
    temporal: TemporalAssessment
    # At least one supporting source is primary or secondary, not tertiary or unrated.
    has_credible_support: bool = False
    # A person confirmed the claim as sufficient (ADR 0018). Used by the loop only: the
    # answer status is computed without it, so a confirmation never raises the status.
    reviewer_confirmed: bool = False


class DraftCheck(_Model):
    """Checks on the draft answer. The advisory LLM check can only block stopping."""

    all_citations_verified: bool
    addresses_all_claims: bool
    advisory_passed: bool | None = None  # None: not run


class LoopState(_Model):
    iterations_used: int = Field(ge=0)
    iteration_limit: int = Field(ge=1)
    budget_exhausted: bool = False
    # None before the first round has finished, so "no progress" cannot apply yet.
    new_sources_last_round: int | None = Field(default=None, ge=0)
    # Pairs the last round left unchecked. A round that checked nothing new but left
    # pairs behind is still progress: the next round checks them.
    unverified_pairs: int = Field(default=0, ge=0)


class SufficiencyState(_Model):
    claims: tuple[ClaimState, ...]
    draft: DraftCheck
    loop: LoopState


class Decision(_Model):
    outcome: Outcome
    gaps: tuple[str, ...]


def _claim_gaps(claim: ClaimState) -> list[str]:
    if claim.reviewer_confirmed:
        return []
    gaps: list[str] = []
    cid = str(claim.claim_id)

    # 1. Terminal status. Insufficient counts as final only after one retry.
    if claim.status is VerificationStatus.PENDING:
        gaps.append(f"{cid}: not verified yet")
    elif claim.status is VerificationStatus.INSUFFICIENT and not claim.retried:
        gaps.append(f"{cid}: insufficient, retry before accepting")

    # 2. Required evidence type and independent corroboration.
    if claim.corroborating_sources < claim.required_sources:
        gaps.append(
            f"{cid}: needs {claim.required_sources} independent sources, "
            f"has {claim.corroborating_sources}"
        )
    if not claim.required_modalities_found:
        gaps.append(f"{cid}: required evidence type missing")

    # 3. A contradiction must be explained or investigated.
    if claim.status is VerificationStatus.CONTRADICTED and not (
        claim.contradiction_explained or claim.investigation_attempted
    ):
        gaps.append(f"{cid}: contradiction unexplained and not investigated")

    # 4. Temporal requirement met, or the evidence age is disclosed.
    within = claim.temporal.status is TemporalStatus.WITHIN_SCOPE
    if not (within or claim.temporal.age_disclosed):
        gaps.append(f"{cid}: evidence date unknown")

    return gaps


def _draft_gaps(draft: DraftCheck) -> list[str]:
    gaps: list[str] = []
    # 5. Draft built only from verified evidence, addressing every query claim.
    if not draft.all_citations_verified:
        gaps.append("draft: a citation is not verified")
    if not draft.addresses_all_claims:
        gaps.append("draft: does not address every query claim")
    if draft.advisory_passed is False:
        gaps.append("draft: advisory check says it does not answer the query")
    return gaps


def assess_sufficiency(state: SufficiencyState) -> Decision:
    """Apply the five sufficiency conditions, then the stalled stop.

    Every failed condition becomes one gap string. A query with no claims is
    never sufficient, because the conditions would otherwise pass vacuously.
    """
    gaps: list[str] = []
    if not state.claims:
        gaps.append("query has no claims")
    for claim in state.claims:
        gaps.extend(_claim_gaps(claim))
    gaps.extend(_draft_gaps(state.draft))

    if not gaps:
        return Decision(outcome=Outcome.SUFFICIENT, gaps=())

    loop = state.loop
    limits_spent = loop.budget_exhausted or loop.iterations_used >= loop.iteration_limit
    no_progress = loop.new_sources_last_round == 0 and loop.unverified_pairs == 0
    outcome = Outcome.STALLED if limits_spent or no_progress else Outcome.CONTINUE
    return Decision(outcome=outcome, gaps=tuple(gaps))
