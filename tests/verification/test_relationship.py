import json
from decimal import Decimal
from uuid import UUID

import pytest

from substantiate.domain.budget import Budget, BudgetExceeded, Limits
from substantiate.domain.claims import Claim
from substantiate.domain.enums import (
    Modality,
    RelationshipType,
    VerificationMethod,
    VerificationStatus,
)
from substantiate.domain.evidence import Evidence, content_hash
from substantiate.domain.spans import CharSpan
from substantiate.llm.client import StructuredClient
from substantiate.llm.fake import ScriptedCompleter
from substantiate.llm.types import Tier
from substantiate.verification.relationship import (
    PROMPT_VERSION,
    PROMPT_VERSION_EVIDENCE_FIRST,
    VerificationFailed,
    status_for,
    verify_pair,
)

CHEAP = ("gemini/gemini-2.5-flash-lite",)
INVESTIGATION = UUID("00000000-0000-4000-8000-000000000001")
SOURCE = UUID("00000000-0000-4000-8000-000000000002")
EVIDENCE_TEXT = "The model reaches 91.2 percent accuracy on FinQA."


def budget(max_cost: str = "1") -> Budget:
    return Budget(
        limits=Limits(
            max_tokens=100_000,
            max_cost_usd=Decimal(max_cost),
            max_calls=50,
            max_seconds=600.0,
        )
    )


def claim() -> Claim:
    return Claim(
        id=UUID("00000000-0000-4000-8000-000000000003"),
        investigation_id=INVESTIGATION,
        text="The model reaches 91 percent accuracy on FinQA.",
        claim_type="numeric",
    )


def evidence(content: str = EVIDENCE_TEXT) -> Evidence:
    return Evidence(
        id=UUID("00000000-0000-4000-8000-000000000004"),
        source_id=SOURCE,
        content=content,
        modality=Modality.TEXT,
        extraction_method="test",
        content_hash=content_hash(content),
    )


def verdict(label: str) -> str:
    return json.dumps({"relationship_type": label, "explanation": "quote"})


def client_for(completer: ScriptedCompleter, max_attempts: int = 3) -> StructuredClient:
    return StructuredClient(
        completer=completer, models={Tier.CHEAP: CHEAP}, max_attempts=max_attempts
    )


@pytest.mark.parametrize(
    ("label", "status"),
    [
        ("supports", VerificationStatus.SUPPORTED),
        ("partially_supports", VerificationStatus.PARTIALLY_SUPPORTED),
        ("contradicts", VerificationStatus.CONTRADICTED),
        ("contextualizes", VerificationStatus.INSUFFICIENT),
        ("does_not_address", VerificationStatus.INSUFFICIENT),
        ("insufficient_information", VerificationStatus.INSUFFICIENT),
    ],
)
def test_each_relationship_maps_to_one_status(
    label: str, status: VerificationStatus
) -> None:
    assert status_for(RelationshipType(label)) is status


def test_verdict_is_stored_with_model_and_prompt_version() -> None:
    completer = ScriptedCompleter([verdict("partially_supports")])

    relationship, result_budget = verify_pair(
        claim(), evidence(), client=client_for(completer), budget=budget()
    )

    assert relationship.relationship_type is RelationshipType.PARTIALLY_SUPPORTS
    assert relationship.verification_status is VerificationStatus.PARTIALLY_SUPPORTED
    assert relationship.verification_method is VerificationMethod.MODEL
    assert relationship.verifier_model == CHEAP[0]
    assert relationship.prompt_version == PROMPT_VERSION
    assert relationship.claim_id == claim().id
    assert relationship.evidence_id == evidence().id
    assert result_budget.spent.calls == 1


def test_claim_and_evidence_are_wrapped_as_data() -> None:
    completer = ScriptedCompleter([verdict("supports")])

    verify_pair(claim(), evidence(), client=client_for(completer), budget=budget())

    prompt = completer.calls[0].prompt
    assert "<claim>The model reaches 91 percent accuracy on FinQA.</claim>" in prompt
    assert f"<evidence>{EVIDENCE_TEXT}</evidence>" in prompt


def test_unknown_label_is_retried_then_fails_cleanly() -> None:
    completer = ScriptedCompleter([verdict("probably")] * 3)

    with pytest.raises(VerificationFailed) as failed:
        verify_pair(claim(), evidence(), client=client_for(completer), budget=budget())
    assert len(completer.calls) == 3
    # The failed attempts are still billed to the run.
    assert failed.value.budget.spent.calls == 3


def test_budget_breach_is_not_turned_into_a_gap() -> None:
    completer = ScriptedCompleter([verdict("supports")])

    with pytest.raises(BudgetExceeded):
        verify_pair(
            claim(),
            evidence(),
            client=client_for(completer),
            budget=budget(max_cost="0.0001"),
        )


def test_evidence_first_prompt_puts_evidence_block_first_and_is_versioned() -> None:
    completer = ScriptedCompleter([verdict("supports")])

    relationship, _ = verify_pair(
        claim(),
        evidence(),
        client=client_for(completer),
        budget=budget(),
        evidence_first=True,
    )

    prompt = completer.calls[0].prompt
    assert prompt.index("<evidence>") < prompt.index("<claim>")
    assert relationship.prompt_version == PROMPT_VERSION_EVIDENCE_FIRST


def test_verdict_on_a_quote_judges_the_quote_and_keeps_its_span() -> None:
    completer = ScriptedCompleter([verdict("partially_supports")])
    quote = "The model reaches 91.2 percent accuracy."
    span = CharSpan(start=0, end=len(quote))

    relationship, _ = verify_pair(
        claim(),
        evidence(),
        client=client_for(completer),
        budget=budget(),
        text=quote,
        span=span,
    )

    assert relationship.span == span
    prompt = completer.calls[0].prompt
    assert quote in prompt
    assert EVIDENCE_TEXT not in prompt


def test_verdict_on_the_whole_passage_has_no_span() -> None:
    completer = ScriptedCompleter([verdict("partially_supports")])

    relationship, _ = verify_pair(
        claim(), evidence(), client=client_for(completer), budget=budget()
    )

    assert relationship.span is None
