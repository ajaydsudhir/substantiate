import re
from datetime import date
from decimal import Decimal
from typing import Any
from uuid import uuid4

from pydantic import BaseModel

from substantiate.domain.budget import Limits, Usage
from substantiate.domain.claims import Claim, EvidenceRelationship, TemporalScope
from substantiate.domain.enums import (
    Modality,
    RelationshipType,
    SourceType,
    VerificationMethod,
    VerificationStatus,
)
from substantiate.domain.investigation import Stage
from substantiate.llm.types import LLMResult, MalformedOutputError
from substantiate.orchestration.answer import answer_node
from substantiate.orchestration.state import (
    InvestigationState,
    SourceFacts,
    initial_state,
)
from substantiate.verification.relationship import status_for

TODAY = date(2026, 12, 1)
RECENT = date(2026, 6, 1)
OLD = date(2024, 1, 1)
QUERY = "does tool X support JSON output"


def _claim(
    status: VerificationStatus,
    text: str = QUERY,
    scope: TemporalScope | None = None,
) -> Claim:
    return Claim(
        id=uuid4(),
        investigation_id=uuid4(),
        text=text,
        claim_type="capability",
        verification_status=status,
        temporal_scope=scope or TemporalScope(),
    )


def _verdict(claim: Claim, evidence_id, kind: RelationshipType) -> EvidenceRelationship:
    return EvidenceRelationship(
        claim_id=claim.id,
        evidence_id=evidence_id,
        relationship_type=kind,
        explanation="quoted",
        verification_method=VerificationMethod.MODEL,
        verification_status=status_for(kind),
        verifier_model="m",
        prompt_version="p",
    )


def _facts(source_type: SourceType, published: date | None) -> SourceFacts:
    return SourceFacts(
        origin=f"doi:10.1000/{uuid4().hex[:8]}",
        source_type=source_type,
        modality=Modality.TEXT,
        published_on=published,
    )


def _state(
    claims: list[Claim],
    relationships: list[EvidenceRelationship] | None = None,
    sources: dict | None = None,
    *,
    outcome: str = "sufficient",
) -> InvestigationState:
    state = initial_state(
        investigation_id=uuid4(),
        session_id=uuid4(),
        query=QUERY,
        limits=Limits(
            max_tokens=100_000,
            max_cost_usd=Decimal("5"),
            max_calls=50,
            max_seconds=600.0,
        ),
        iteration_limit=3,
    )
    state["claims"] = claims
    state["iteration"] = 1
    state["new_sources"] = 1
    state["relationships"] = relationships or []
    state["sources"] = sources or {}
    state["outcome"] = outcome
    state["open_gaps"] = []
    return state


class EchoDrafter:
    """Fake strong tier: one sentence per claim label, restating that claim's text."""

    def __init__(self) -> None:
        self.prompts: list[str] = []

    def generate(
        self,
        *,
        prompt: str,
        schema: type[BaseModel],
        tier: Any,
        budget: Any,
        images=(),
        allowed_providers=None,
    ):
        self.prompts.append(prompt)
        labels = re.findall(r"^(C\d+): (.+)$", prompt, flags=re.MULTILINE)
        sentences = [{"text": text, "claim_labels": [label]} for label, text in labels]
        output = schema.model_validate({"sentences": sentences})
        return LLMResult(
            output=output, model="fake/strong", usage=Usage(), budget=budget
        )


def _answer(state: InvestigationState, client: Any = None) -> dict[str, Any]:
    drafter = client or EchoDrafter()
    return answer_node(today=lambda: TODAY, client=drafter, load=lambda ids: {})(state)


def test_supported_claim_with_a_primary_recent_source_is_strong() -> None:
    evidence = uuid4()
    claim = _claim(VerificationStatus.SUPPORTED)
    state = _state(
        [claim],
        [_verdict(claim, evidence, RelationshipType.SUPPORTS)],
        {evidence: _facts(SourceType.PEER_REVIEWED_PAPER, RECENT)},
    )

    update = _answer(state)

    assert update["answer_status"] == "strong"
    assert update["answer"].startswith("Verified:")
    assert QUERY in update["answer"]
    assert "Gaps:" not in update["answer"]


def test_nothing_verified_gives_none_and_hides_the_body() -> None:
    claim = _claim(VerificationStatus.PENDING)
    update = _answer(_state([claim], outcome="stalled"))

    assert update["answer_status"] == "none"
    assert update["answer"].startswith("No verified answer:")
    assert QUERY not in update["answer"]


def test_contradicted_claim_gives_contradictory() -> None:
    evidence = uuid4()
    claim = _claim(VerificationStatus.CONTRADICTED)
    state = _state(
        [claim],
        [_verdict(claim, evidence, RelationshipType.SUPPORTS)],
        {evidence: _facts(SourceType.PEER_REVIEWED_PAPER, RECENT)},
    )

    assert _answer(state)["answer_status"] == "contradictory"


def test_partly_supported_claim_gives_limited() -> None:
    evidence = uuid4()
    claim = _claim(VerificationStatus.PARTIALLY_SUPPORTED)
    state = _state(
        [claim],
        [_verdict(claim, evidence, RelationshipType.PARTIALLY_SUPPORTS)],
        {evidence: _facts(SourceType.PEER_REVIEWED_PAPER, RECENT)},
    )

    assert _answer(state)["answer_status"] == "limited"


def test_insufficient_claim_gives_insufficient_and_lists_the_gap() -> None:
    evidence = uuid4()
    good = _claim(VerificationStatus.SUPPORTED, text="claim one")
    weak = _claim(VerificationStatus.INSUFFICIENT, text="claim two")
    state = _state(
        [good, weak],
        [_verdict(good, evidence, RelationshipType.SUPPORTS)],
        {evidence: _facts(SourceType.PEER_REVIEWED_PAPER, RECENT)},
        outcome="continue",
    )

    update = _answer(state)

    assert update["answer_status"] == "insufficient"
    assert "Gaps:" in update["answer"]
    assert "claim one" in update["answer"]


def test_claim_without_support_is_flagged_as_uncited() -> None:
    evidence = uuid4()
    good = _claim(VerificationStatus.SUPPORTED, text="claim one")
    weak = _claim(VerificationStatus.INSUFFICIENT, text="claim two")
    state = _state(
        [good, weak],
        [_verdict(good, evidence, RelationshipType.SUPPORTS)],
        {evidence: _facts(SourceType.PEER_REVIEWED_PAPER, RECENT)},
        outcome="continue",
    )

    update = _answer(state)

    (event,) = update["trace"]
    assert event.decision["citations_ok"] is False
    assert event.decision["sentences"] == 1
    assert "claim two" not in update["answer"]


def test_only_tertiary_support_gives_unreliable() -> None:
    evidence = uuid4()
    claim = _claim(VerificationStatus.SUPPORTED)
    state = _state(
        [claim],
        [_verdict(claim, evidence, RelationshipType.SUPPORTS)],
        {evidence: _facts(SourceType.SOCIAL_POST, RECENT)},
    )

    assert _answer(state)["answer_status"] == "unreliable"


def test_evidence_older_than_the_claim_period_gives_outdated() -> None:
    evidence = uuid4()
    claim = _claim(
        VerificationStatus.SUPPORTED,
        scope=TemporalScope(start=date(2026, 1, 1), end=date(2026, 12, 31)),
    )
    state = _state(
        [claim],
        [_verdict(claim, evidence, RelationshipType.SUPPORTS)],
        {evidence: _facts(SourceType.PEER_REVIEWED_PAPER, OLD)},
    )

    update = _answer(state)

    assert update["answer_status"] == "outdated"
    assert update["answer"].startswith("Outdated:")


def test_trace_event_records_status_citations_and_zero_cost() -> None:
    evidence = uuid4()
    claim = _claim(VerificationStatus.SUPPORTED)
    state = _state(
        [claim],
        [_verdict(claim, evidence, RelationshipType.SUPPORTS)],
        {evidence: _facts(SourceType.PEER_REVIEWED_PAPER, RECENT)},
    )

    (event,) = _answer(state)["trace"]

    assert event.stage is Stage.ANSWER
    assert event.cost_usd == Decimal(0)
    assert event.decision == {
        "status": "strong",
        "sentences": 1,
        "drafted": True,
        "citations_ok": True,
        "gaps": 0,
    }


def test_run_gaps_are_listed_in_the_answer() -> None:
    evidence = uuid4()
    claim = _claim(VerificationStatus.SUPPORTED)
    state = _state(
        [claim],
        [_verdict(claim, evidence, RelationshipType.SUPPORTS)],
        {evidence: _facts(SourceType.PEER_REVIEWED_PAPER, RECENT)},
    )
    state["gaps"] = ["web failed for claim 1234"]

    update = _answer(state)

    assert "Gaps:" in update["answer"]
    assert "web failed for claim 1234" in update["answer"]


def test_exhausted_budget_is_disclosed_in_the_answer() -> None:
    evidence = uuid4()
    claim = _claim(VerificationStatus.SUPPORTED)
    state = _state(
        [claim],
        [_verdict(claim, evidence, RelationshipType.SUPPORTS)],
        {evidence: _facts(SourceType.PEER_REVIEWED_PAPER, RECENT)},
    )
    state["spent"] = Usage(calls=50)  # the run's call limit is used up

    update = _answer(state)

    assert "investigation budget used up before the answer" in update["answer"]


def _stopped_at_limit_with_advisory(advisory_passed: bool | None) -> InvestigationState:
    evidence = uuid4()
    claim = _claim(VerificationStatus.SUPPORTED)
    state = _state(
        [claim],
        [_verdict(claim, evidence, RelationshipType.SUPPORTS)],
        {evidence: _facts(SourceType.PEER_REVIEWED_PAPER, RECENT)},
    )
    # The last round was the iteration limit, so the loop stops here.
    state["iteration"] = state["iteration_limit"]
    state["advisory_passed"] = advisory_passed
    return state


def test_advisory_no_from_the_last_assess_is_kept_when_the_loop_stops() -> None:
    # Regression: the answer rebuilt its draft check without the advisory result, so
    # a "no" was lost and a stopped run could still be shown as STRONG.
    assert _answer(_stopped_at_limit_with_advisory(False))["answer_status"] != "strong"


def test_advisory_yes_at_the_limit_keeps_strong() -> None:
    assert _answer(_stopped_at_limit_with_advisory(True))["answer_status"] == "strong"


def test_answer_claim_ids_name_the_claims_that_became_sentences() -> None:
    evidence = uuid4()
    supported = _claim(VerificationStatus.SUPPORTED, text="Tool X returns JSON.")
    unsupported = _claim(VerificationStatus.PENDING, text="Tool X is free.")
    state = _state(
        [supported, unsupported],
        [_verdict(supported, evidence, RelationshipType.SUPPORTS)],
        {evidence: _facts(SourceType.PEER_REVIEWED_PAPER, RECENT)},
    )

    update = _answer(state)

    assert update["answer_claim_ids"] == [supported.id]
    assert "Tool X returns JSON." in update["answer"]
    assert "Tool X is free." not in update["answer"]


def test_answer_confidence_is_high_for_a_well_supported_answer() -> None:
    evidence = uuid4()
    claim = _claim(VerificationStatus.SUPPORTED)
    state = _state(
        [claim],
        [_verdict(claim, evidence, RelationshipType.SUPPORTS)],
        {evidence: _facts(SourceType.PEER_REVIEWED_PAPER, RECENT)},
    )

    assert _answer(state)["answer_confidence"] == "high"


class ScriptedDrafter:
    """Fake strong tier that returns a fixed draft, or raises, and records prompts."""

    def __init__(self, reply: dict[str, Any] | Exception) -> None:
        self.reply = reply
        self.prompts: list[str] = []

    def generate(
        self,
        *,
        prompt: str,
        schema: type[BaseModel],
        tier: Any,
        budget: Any,
        images=(),
        allowed_providers=None,
    ):
        self.prompts.append(prompt)
        if isinstance(self.reply, Exception):
            raise self.reply
        output = schema.model_validate(self.reply)
        return LLMResult(
            output=output, model="fake/strong", usage=Usage(), budget=budget
        )


def _accepted_and_weak_state() -> tuple[InvestigationState, Claim, Claim]:
    evidence = uuid4()
    good = _claim(VerificationStatus.SUPPORTED, text="claim one")
    weak = _claim(VerificationStatus.INSUFFICIENT, text="secret unaccepted claim")
    state = _state(
        [good, weak],
        [_verdict(good, evidence, RelationshipType.SUPPORTS)],
        {evidence: _facts(SourceType.PEER_REVIEWED_PAPER, RECENT)},
        outcome="continue",
    )
    return state, good, weak


def test_unaccepted_claim_text_never_reaches_the_drafting_prompt() -> None:
    state, _, _ = _accepted_and_weak_state()
    drafter = ScriptedDrafter({"sentences": [{"text": "x", "claim_labels": ["C1"]}]})

    _answer(state, drafter)

    assert "claim one" in drafter.prompts[0]
    assert "secret unaccepted claim" not in drafter.prompts[0]


def test_sentence_naming_no_accepted_claim_is_removed() -> None:
    state, _, _ = _accepted_and_weak_state()
    drafter = ScriptedDrafter(
        {
            "sentences": [
                {"text": "Kept sentence.", "claim_labels": ["C1"]},
                {"text": "Removed sentence.", "claim_labels": ["C2"]},
            ]
        }
    )

    update = _answer(state, drafter)

    assert "Kept sentence." in update["answer"]
    assert "Removed sentence." not in update["answer"]


def test_failing_drafter_falls_back_to_the_claim_texts_and_says_so() -> None:
    state, _, _ = _accepted_and_weak_state()
    drafter = ScriptedDrafter(MalformedOutputError("bad reply"))

    update = _answer(state, drafter)

    assert "claim one" in update["answer"]
    assert "answer drafting failed: template body used" in update["answer"]
    assert update["trace"][0].decision["drafted"] is False


def test_status_statement_is_fixed_whatever_the_draft_says() -> None:
    state, _, _ = _accepted_and_weak_state()
    drafter = ScriptedDrafter(
        {"sentences": [{"text": "Certainly true.", "claim_labels": ["C1"]}]}
    )

    update = _answer(state, drafter)

    assert update["answer_status"] == "insufficient"
    assert update["answer"].startswith("Insufficient:")


def test_unaddressed_question_makes_a_supported_answer_insufficient() -> None:
    evidence = uuid4()
    good = _claim(VerificationStatus.SUPPORTED, text="claim one")
    question = _claim(VerificationStatus.PENDING, text="question still open")
    state = _state(
        [good, question],
        [_verdict(good, evidence, RelationshipType.SUPPORTS)],
        {evidence: _facts(SourceType.PEER_REVIEWED_PAPER, RECENT)},
        outcome="stalled",
    )
    state["questions"] = [question]

    update = _answer(state)

    assert update["answer_status"] == "insufficient"
    assert "claim one" in update["answer"]
    assert "question still open" not in update["answer"]


def test_a_reviewer_confirmation_leaves_the_status_unchanged() -> None:
    # ADR 0018 (step 255): a confirmation on a claim with no support does not change the
    # answer status, and does not make the claim an answer sentence. It adds a note.
    claim = _claim(VerificationStatus.INSUFFICIENT)
    plain = _state([claim])
    confirmed = _state([claim])
    confirmed["confirmed"] = [claim.id]

    before = _answer(plain)
    after = _answer(confirmed)

    assert after["answer_status"] == before["answer_status"]
    assert after["answer_claim_ids"] == before["answer_claim_ids"] == []
    assert "Reviewer confirmed:" not in before["answer"]
    assert "Reviewer confirmed:" in after["answer"]
    assert claim.text in after["answer"]
