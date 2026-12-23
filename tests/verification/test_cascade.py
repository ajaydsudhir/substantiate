import json
from decimal import Decimal
from uuid import UUID

from substantiate.domain.budget import Budget, Limits
from substantiate.domain.claims import Claim
from substantiate.domain.enums import Modality, RelationshipType
from substantiate.domain.evidence import Evidence, content_hash
from substantiate.llm.client import StructuredClient
from substantiate.llm.fake import ScriptedCompleter
from substantiate.llm.types import Tier
from substantiate.verification.cascade import verify_with_cascade

CHEAP = ("gemini/gemini-2.5-flash-lite",)
STRONG = ("anthropic/claude-haiku-5-5",)
INVESTIGATION = UUID("00000000-0000-4000-8000-000000000001")
TEXT = "The model reaches 91.2 percent accuracy."


def budget() -> Budget:
    return Budget(
        limits=Limits(
            max_tokens=500_000,
            max_cost_usd=Decimal("5"),
            max_calls=50,
            max_seconds=600.0,
        )
    )


def claim() -> Claim:
    return Claim(
        id=UUID("00000000-0000-4000-8000-000000000003"),
        investigation_id=INVESTIGATION,
        text="The model reaches 91 percent accuracy.",
        claim_type="numeric",
    )


def evidence() -> Evidence:
    return Evidence(
        id=UUID("00000000-0000-4000-8000-000000000004"),
        source_id=UUID("00000000-0000-4000-8000-000000000002"),
        content=TEXT,
        modality=Modality.TEXT,
        extraction_method="test",
        content_hash=content_hash(TEXT),
    )


def verdict(label: str) -> str:
    return json.dumps({"relationship_type": label, "explanation": "quote"})


def client_for(completer: ScriptedCompleter) -> StructuredClient:
    return StructuredClient(
        completer=completer, models={Tier.CHEAP: CHEAP, Tier.STRONG: STRONG}
    )


def test_agreeing_cheap_verdicts_do_not_escalate() -> None:
    completer = ScriptedCompleter([verdict("supports"), verdict("supports")])

    result = verify_with_cascade(
        claim(), evidence(), client=client_for(completer), budget=budget()
    )

    assert result.escalated is False
    assert result.relationship.relationship_type is RelationshipType.SUPPORTS
    assert [c.model for c in completer.calls] == [CHEAP[0], CHEAP[0]]


def test_disagreement_escalates_once_to_the_strong_tier() -> None:
    completer = ScriptedCompleter(
        [verdict("supports"), verdict("partially_supports"), verdict("contradicts")]
    )

    result = verify_with_cascade(
        claim(), evidence(), client=client_for(completer), budget=budget()
    )

    assert result.escalated is True
    assert result.relationship.relationship_type is RelationshipType.CONTRADICTS
    assert [c.model for c in completer.calls] == [CHEAP[0], CHEAP[0], STRONG[0]]


def test_cheap_orderings_differ_in_prompt_and_version() -> None:
    completer = ScriptedCompleter([verdict("supports"), verdict("supports")])

    result = verify_with_cascade(
        claim(), evidence(), client=client_for(completer), budget=budget()
    )

    first, second = (c.prompt for c in completer.calls)
    assert first.index("<claim>") < first.index("<evidence>")
    assert second.index("<evidence>") < second.index("<claim>")
    assert result.relationship.prompt_version == "verify-v1"


def test_failed_cheap_round_escalates_instead_of_failing() -> None:
    completer = ScriptedCompleter(
        [
            "not json",  # cheap round 1: three malformed replies, no verdict
            "still not json",
            "bad",
            verdict("supports"),  # cheap round 2: a verdict
            verdict("insufficient_information"),  # strong tier decides
        ]
    )

    result = verify_with_cascade(
        claim(), evidence(), client=client_for(completer), budget=budget()
    )

    assert result.escalated is True
    assert result.relationship.relationship_type is (
        RelationshipType.INSUFFICIENT_INFORMATION
    )
    assert [c.model for c in completer.calls][-1] == STRONG[0]
    # Three malformed attempts, one valid cheap reply, one strong reply.
    assert result.budget.spent.calls == 5
