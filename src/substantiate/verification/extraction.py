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

from collections.abc import Callable, Sequence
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
from substantiate.verification.acceptance import Judged, claim_status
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


def extract_claims(
    question: Claim,
    passages: Sequence[Evidence],
    *,
    client: LLMClient,
    budget: Budget,
    make_id: Callable[[], UUID] = uuid4,
    judge: bool = True,
    source_of: Callable[[UUID], tuple[str, SourceTier]] | None = None,
) -> Extraction:
    """Propose candidates for one question and settle each with the acceptance rule.

    The Writer proposes; the cascade judges each candidate against every passage; the
    acceptance rule (verification.acceptance) sets the status. A candidate that no
    passage supports is kept as INSUFFICIENT, so a later round can search for it. A
    candidate that cites no known passage is dropped with a gap. A failed proposal
    gives no claims and a gap. A failed verdict drops that candidate, because an
    unjudged passage could contradict it. A spent budget is not caught here.

    `source_of` gives each passage's (origin, tier). Without it, each source is its own
    origin and counts as primary.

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
    by_id = {ev.id: ev for ev in passages}

    def default_source(evidence_id: UUID) -> tuple[str, SourceTier]:
        return str(by_id[evidence_id].source_id), SourceTier.PRIMARY

    source = source_of or default_source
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
        if not known:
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
                    evidence_id=labelled[label].id,
                    relationship_type=RelationshipType.SUPPORTS,
                    explanation=NO_JUDGE_EXPLANATION,
                    verification_method=VerificationMethod.RULE,
                    verification_status=VerificationStatus.SUPPORTED,
                )
                for label in known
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

        judged = [Judged(verdict, *source(verdict.evidence_id)) for verdict in verdicts]
        status = claim_status(judged)
        claims.append(candidate.model_copy(update={"verification_status": status}))
        relationships.extend(verdicts)

    return Extraction(tuple(claims), tuple(relationships), tuple(gaps), budget)
