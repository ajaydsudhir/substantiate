"""Claim extraction from retrieved evidence (step 249).

For one question, one model call proposes candidate claims. Each candidate names
the passages it paraphrases, by the labels P1, P2, ... given in that call only.
A label outside the question's retrieved passages is dropped. Each candidate is
then judged against every retrieved passage of the question. A candidate is kept
when a cited passage supports it. If another retrieved passage contradicts it, the
claim is kept as a conflict (status contradicted), so the answer can say that sources
disagree and the investigate node can search for the reason. A candidate with no
supporting citation is rejected.

Accepted candidates become Claim objects with their verdicts as evidence links.
Passage text is untrusted: it goes through neutralise() before it reaches a prompt.
Tier: cheap (architecture section 7).
"""

from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from typing import Final
from uuid import UUID, uuid4

from substantiate.agents.writer import MAX_PASSAGES, propose_candidates
from substantiate.domain.budget import Budget
from substantiate.domain.claims import Claim, EvidenceRelationship
from substantiate.domain.enums import (
    RelationshipType,
    SourceTier,
    VerificationMethod,
    VerificationStatus,
)
from substantiate.domain.evidence import Evidence
from substantiate.llm.types import LLMClient, LLMError
from substantiate.verification.relationship import VerificationFailed, verify_pair

PROMPT_VERSION: Final = "extract-v1"
NO_JUDGE_EXPLANATION: Final = (
    "ablation without verifier: cited passage counted as support"
)
_TAGS: Final = ("question", "passage")


@dataclass(frozen=True)
class Extraction:
    claims: tuple[Claim, ...]
    relationships: tuple[EvidenceRelationship, ...]
    gaps: tuple[str, ...]
    budget: Budget


def _primary_flags(
    verdicts: Sequence[EvidenceRelationship],
    cited_ids: set[UUID],
    tier_of: Callable[[UUID], SourceTier] | None,
) -> tuple[bool, bool]:
    """(a cited primary source supports, a primary source contradicts). Without tiers,
    (False, True): no demotion, the old rule."""
    if tier_of is None:
        return False, True
    primary_support = any(
        v.relationship_type is RelationshipType.SUPPORTS
        and v.evidence_id in cited_ids
        and tier_of(v.evidence_id) is SourceTier.PRIMARY
        for v in verdicts
    )
    primary_contradiction = any(
        v.relationship_type is RelationshipType.CONTRADICTS
        and tier_of(v.evidence_id) is SourceTier.PRIMARY
        for v in verdicts
    )
    return primary_support, primary_contradiction


def candidate_status(
    cited: Iterable[RelationshipType],
    retrieved: Iterable[RelationshipType],
    *,
    primary_support: bool = False,
    primary_contradiction: bool = True,
) -> VerificationStatus | None:
    """Status of a candidate claim, or None when it is rejected.

    Rejected: no cited passage supports it. Contradicted: a cited passage supports it
    and another retrieved passage contradicts it (kept as a conflict). Supported: a
    cited passage supports it and none contradicts it. Only verifier verdicts count.

    Source tiers: when a primary source supports the claim and only non-primary
    sources contradict it, the primary decides and the claim is supported. Both
    sides stay as relationships. The defaults keep the rule without tier information.
    """
    if RelationshipType.SUPPORTS not in cited:
        return None
    if RelationshipType.CONTRADICTS not in retrieved:
        return VerificationStatus.SUPPORTED
    if primary_support and not primary_contradiction:
        return VerificationStatus.SUPPORTED
    return VerificationStatus.CONTRADICTED


def extract_claims(
    question: Claim,
    passages: Sequence[Evidence],
    *,
    client: LLMClient,
    budget: Budget,
    make_id: Callable[[], UUID] = uuid4,
    judge: bool = True,
    tier_of: Callable[[UUID], SourceTier] | None = None,
) -> Extraction:
    """Propose candidates for one question and keep those the verifier accepts.

    A failed proposal call gives no claims and a gap. A failed verdict rejects its
    candidate, because an unjudged passage could contradict it. A spent budget is
    not caught here: it must stop the run.

    With `judge=False` (the no-verifier ablation) no verdict is asked: a candidate
    that cites a known passage is accepted on that citation alone, as RULE evidence.
    """
    gaps: list[str] = []
    if len(passages) > MAX_PASSAGES:
        gaps.append(
            f"{len(passages) - MAX_PASSAGES} passages for question {question.id} "
            f"not used (limit {MAX_PASSAGES})"
        )
    passages = list(passages[:MAX_PASSAGES])
    labelled = {f"P{index}": ev for index, ev in enumerate(passages, start=1)}
    try:
        proposal = propose_candidates(
            question.text, passages, client=client, budget=budget
        )
    except LLMError as error:
        gaps.append(f"extraction failed for question {question.id}")
        return Extraction((), (), tuple(gaps), error.budget or budget)
    budget = proposal.budget

    claims: list[Claim] = []
    relationships: list[EvidenceRelationship] = []
    for draft in proposal.output.candidates:
        labels = set(draft.passage_labels)
        known = labels & labelled.keys()
        if known != labels:
            gaps.append(f"candidate cites an unknown passage: {draft.text[:60]}")
        cited_ids = {labelled[label].id for label in known}
        if not cited_ids:
            continue

        candidate = Claim(
            id=make_id(),
            investigation_id=question.investigation_id,
            text=draft.text,
            claim_type=question.claim_type,
            required_evidence=question.required_evidence,
        )
        if not judge:
            claims.append(
                candidate.model_copy(
                    update={"verification_status": VerificationStatus.SUPPORTED}
                )
            )
            relationships.extend(
                EvidenceRelationship(
                    claim_id=candidate.id,
                    evidence_id=evidence_id,
                    relationship_type=RelationshipType.SUPPORTS,
                    explanation=NO_JUDGE_EXPLANATION,
                    verification_method=VerificationMethod.RULE,
                    verification_status=VerificationStatus.SUPPORTED,
                )
                for evidence_id in cited_ids
            )
            continue

        verdicts: list[EvidenceRelationship] = []
        failed = False
        for evidence in passages:
            try:
                verdict, budget = verify_pair(
                    candidate, evidence, client=client, budget=budget
                )
            except VerificationFailed as error:
                budget = error.budget
                failed = True
                break
            verdicts.append(verdict)
        if failed:
            gaps.append(f"no verdict for candidate: {draft.text[:60]}")
            continue

        cited_types = [
            v.relationship_type for v in verdicts if v.evidence_id in cited_ids
        ]
        primary_support, primary_contradiction = _primary_flags(
            verdicts, cited_ids, tier_of
        )
        status = candidate_status(
            cited_types,
            [v.relationship_type for v in verdicts],
            primary_support=primary_support,
            primary_contradiction=primary_contradiction,
        )
        if status is not None:
            claims.append(candidate.model_copy(update={"verification_status": status}))
            relationships.extend(verdicts)

    return Extraction(tuple(claims), tuple(relationships), tuple(gaps), budget)
