"""Answer node: the status rule names the answer; the body cites verified evidence.

The body is drafted by the strong tier from the supported claims only, with their
evidence excerpts. Each drafted sentence names its claims, and a sentence is kept
only if every claim it names is supported and cited. If drafting fails, or no
sentence survives, the body is the supported claim texts in order, with no model
prose. The status statement and the gap list are fixed text.

The citation check of every claim feeds the draft check, so the sufficiency rule and
the status use real citations instead of the placeholders the assess node uses.
"""

from collections.abc import Callable, Mapping, Sequence
from datetime import date
from decimal import Decimal
from typing import Any
from uuid import UUID

from substantiate.agents.writer import DraftBody, draft_body
from substantiate.domain.answer_confidence import answer_confidence
from substantiate.domain.answer_status import answer_status
from substantiate.domain.budget import BudgetExceeded, Usage
from substantiate.domain.claims import Claim, EvidenceRelationship
from substantiate.domain.enums import RelationshipType, SourceTier, VerificationStatus
from substantiate.domain.investigation import AgentName, Stage
from substantiate.domain.sufficiency import (
    ClaimState,
    DraftCheck,
    SufficiencyState,
    assess_sufficiency,
)
from substantiate.domain.tiering import assign_tier
from substantiate.llm.types import LLMClient, LLMError
from substantiate.orchestration.assess import SUPPORTING, claim_state, loop_state
from substantiate.orchestration.intake import Node, trace_event
from substantiate.orchestration.state import (
    BudgetExhausted,
    InvestigationState,
    SourceFacts,
    question_ids,
    remaining,
)
from substantiate.orchestration.work import EvidenceLoader
from substantiate.verification.answer import SupportedClaim, claim_label, compose
from substantiate.verification.citation import (
    AnswerClaim,
    check_citations,
    verified_pairs,
)

EXCERPTS_PER_CLAIM = 3
EXCERPT_CHARS = 600


def _valid_sentences(
    draft: DraftBody,
    accepted: Sequence[Claim],
    cited: dict[UUID, list[UUID]],
) -> list[str]:
    """Drafted sentences whose named claims are all accepted and cited (citation check).

    A sentence with an unknown label, or naming any claim without verified support,
    is dropped whole: a partly supported sentence would state more than its evidence.
    """
    by_label = {claim_label(index): claim for index, claim in enumerate(accepted)}
    supported = frozenset(
        (claim.id, evidence_id) for claim in accepted for evidence_id in cited[claim.id]
    )
    kept: list[str] = []
    for sentence in draft.sentences:
        named = [by_label.get(label) for label in sentence.claim_labels]
        if any(claim is None for claim in named):
            continue
        if all(
            check_citations(
                [
                    AnswerClaim(
                        text=sentence.text,
                        claim_id=claim.id,
                        cited_evidence=tuple(cited[claim.id]),
                    )
                ],
                supported,
            ).ok
            for claim in named
            if claim is not None
        ):
            kept.append(sentence.text)
    return kept


def _draft(
    state: InvestigationState,
    *,
    client: LLMClient,
    load: EvidenceLoader,
    accepted: Sequence[Claim],
    cited: dict[UUID, list[UUID]],
) -> tuple[str | None, list[str], Usage]:
    """The drafted body, or None with a gap that says why the template is used."""
    if not accepted:
        return None, [], Usage()
    try:
        share = remaining(state)
    except BudgetExhausted:
        return None, ["answer drafting skipped: budget used up"], Usage()

    loaded = load(list({eid for claim in accepted for eid in cited[claim.id]}))
    supported = [
        SupportedClaim(
            text=claim.text,
            excerpts=tuple(
                loaded[eid][0].content[:EXCERPT_CHARS]
                for eid in cited[claim.id][:EXCERPTS_PER_CLAIM]
                if eid in loaded
            ),
        )
        for claim in accepted
    ]
    try:
        result = draft_body(state["query"], supported, client=client, budget=share)
    except (LLMError, BudgetExceeded) as error:
        # Money a failed call spent still counts; the template body is used instead.
        spent = (
            error.budget.spent.since(share.spent)
            if error.budget is not None
            else Usage()
        )
        return None, ["answer drafting failed: template body used"], spent

    spent = result.budget.spent.since(share.spent)
    sentences = _valid_sentences(result.output, accepted, cited)
    if not sentences:
        return None, ["drafted answer had no valid sentence: template body used"], spent
    return "\n".join(sentences), [], spent


def _at_the_end(
    claim: Claim,
    state: InvestigationState,
    when: date,
    relationships: list[EvidenceRelationship],
    questions: frozenset[UUID],
) -> ClaimState:
    """Sufficiency input for one claim when the run has ended.

    During the loop an unaddressed question is pending, so the loop keeps searching.
    Once the run has ended without an extracted claim for it, the evidence does not
    settle it, so it is insufficient (answer status `insufficient`, ADR 0017).
    """
    current = claim_state(claim, state, when, relationships)
    if claim.id not in questions:
        return current
    return current.model_copy(
        update={"status": VerificationStatus.INSUFFICIENT, "retried": True}
    )


def dispute_lines(
    accepted: Sequence[Claim],
    relationships: Sequence[EvidenceRelationship],
    sources: Mapping[UUID, SourceFacts],
) -> list[str]:
    """One line per contradicting source below primary tier.

    The primary source decides the status (5.3). The answer still names who disagrees.
    """
    lines: list[str] = []
    for claim in accepted:
        for rel in relationships:
            if (
                rel.claim_id != claim.id
                or rel.relationship_type is not RelationshipType.CONTRADICTS
            ):
                continue
            facts = sources.get(rel.evidence_id)
            if facts is None:
                continue
            tier = assign_tier(facts.source_type, facts.origin).tier
            if tier is SourceTier.PRIMARY:
                continue
            lines.append(f"{facts.origin} ({tier.value}) disagrees with: {claim.text}")
    return lines


def answer_node(
    *, today: Callable[[], date], client: LLMClient, load: EvidenceLoader
) -> Node:
    def node(state: InvestigationState) -> dict[str, Any]:
        when = today()
        relationships = list(state.get("relationships", []))
        claims = list(state.get("claims", []))
        # An unaddressed question is in `claims` so the sufficiency rule sees the gap,
        # but it is never an answer sentence (ADR 0017): only extracted claims are.
        questions = question_ids(state)
        drafted_from = [c for c in claims if c.id not in questions]

        cited: dict[UUID, list[UUID]] = {}
        for rel in relationships:
            if rel.verification_status in SUPPORTING:
                cited.setdefault(rel.claim_id, []).append(rel.evidence_id)
        # Every claim is an answer sentence, so a claim with no supporting evidence
        # is checked as uncited instead of being dropped before the check.
        answer_claims = [
            AnswerClaim(
                text=c.text, claim_id=c.id, cited_evidence=tuple(cited.get(c.id, ()))
            )
            for c in drafted_from
        ]
        citations = check_citations(
            answer_claims,
            verified_pairs(
                (r.claim_id, r.evidence_id, r.verification_status)
                for r in relationships
            ),
        )
        sentences = [sentence for sentence in answer_claims if sentence.cited_evidence]
        sufficiency = SufficiencyState(
            claims=tuple(
                _at_the_end(c, state, when, relationships, questions) for c in claims
            ),
            draft=DraftCheck(
                all_citations_verified=citations.ok,
                addresses_all_claims=not any(c.id in questions for c in claims)
                and all(c.id in cited for c in drafted_from),
                advisory_passed=state.get("advisory_passed"),
            ),
            loop=loop_state(state),
        )
        decision = assess_sufficiency(sufficiency)
        status = answer_status(sufficiency, decision)
        accepted = [c for c in drafted_from if c.id in cited]
        drafted, draft_gaps, spent = _draft(
            state, client=client, load=load, accepted=accepted, cited=cited
        )
        template = "\n".join(sentence.text for sentence in sentences) or None
        body = drafted if drafted is not None else template
        # The answer discloses what the run could not do: failed workers, skipped
        # checks, and a budget used up before the loop could finish.
        gaps = [*decision.gaps, *state.get("gaps", []), *draft_gaps]
        if sufficiency.loop.budget_exhausted:
            gaps.append("investigation budget used up before the answer")

        confirmed = set(state.get("confirmed", []))
        notes = [c.text for c in claims if c.id in confirmed and c.id not in questions]
        disputes = dispute_lines(accepted, relationships, state.get("sources", {}))
        return {
            "answer_status": status.value,
            "answer": compose(status, body, gaps, notes, disputes),
            "answer_claim_ids": [c.id for c in accepted],
            "answer_confidence": answer_confidence(sufficiency.claims, len(gaps)).value,
            "spent": spent,
            "trace": [
                trace_event(
                    state,
                    Stage.ANSWER,
                    {
                        "status": status.value,
                        "sentences": len(sentences),
                        "drafted": drafted is not None,
                        "citations_ok": citations.ok,
                        "gaps": len(gaps),
                    },
                    Decimal(0),
                    agent=AgentName.WRITER,
                )
            ],
        }

    return node
