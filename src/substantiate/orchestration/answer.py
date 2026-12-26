"""Answer node: the status rule names the answer; each sentence cites verified evidence.

The answer is built from the claims, not drafted by a model. Each claim becomes one
sentence that cites exactly the evidence that supports it. A claim with no support is
flagged as uncited and left out of the body. The citation check runs on every
sentence, and its result feeds the draft check, so the sufficiency rule and the status
use real citations instead of the placeholders the assess node uses. A model-drafted
body would need a structured draft that names its citations;
verification.answer.draft_body returns free text, so it is not used.
"""

from collections.abc import Callable
from datetime import date
from decimal import Decimal
from typing import Any
from uuid import UUID

from substantiate.domain.answer_confidence import answer_confidence
from substantiate.domain.answer_status import answer_status
from substantiate.domain.investigation import Stage
from substantiate.domain.sufficiency import (
    DraftCheck,
    SufficiencyState,
    assess_sufficiency,
)
from substantiate.orchestration.assess import SUPPORTING, claim_state, loop_state
from substantiate.orchestration.intake import Node, trace_event
from substantiate.orchestration.state import InvestigationState
from substantiate.verification.answer import compose
from substantiate.verification.citation import (
    AnswerClaim,
    check_citations,
    verified_pairs,
)


def answer_node(*, today: Callable[[], date]) -> Node:
    def node(state: InvestigationState) -> dict[str, Any]:
        when = today()
        relationships = list(state.get("relationships", []))
        claims = list(state.get("claims", []))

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
            for c in claims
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
            claims=tuple(claim_state(c, state, when, relationships) for c in claims),
            draft=DraftCheck(
                all_citations_verified=citations.ok,
                addresses_all_claims=all(c.id in cited for c in claims),
                advisory_passed=state.get("advisory_passed"),
            ),
            loop=loop_state(state),
        )
        decision = assess_sufficiency(sufficiency)
        status = answer_status(sufficiency, decision)
        body = "\n".join(sentence.text for sentence in sentences) or None
        # The answer discloses what the run could not do: failed workers, skipped
        # checks, and a budget used up before the loop could finish.
        gaps = [*decision.gaps, *state.get("gaps", [])]
        if sufficiency.loop.budget_exhausted:
            gaps.append("investigation budget used up before the answer")

        return {
            "answer_status": status.value,
            "answer": compose(status, body, gaps),
            "answer_claim_ids": [c.id for c in claims if c.id in cited],
            "answer_confidence": answer_confidence(sufficiency.claims, len(gaps)).value,
            "trace": [
                trace_event(
                    state,
                    Stage.ANSWER,
                    {
                        "status": status.value,
                        "sentences": len(sentences),
                        "citations_ok": citations.ok,
                        "gaps": len(gaps),
                    },
                    Decimal(0),
                )
            ],
        }

    return node
