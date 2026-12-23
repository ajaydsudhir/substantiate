import json
from decimal import Decimal
from uuid import UUID

from substantiate.domain.budget import Budget, Limits
from substantiate.domain.enums import SourceTier, SourceType
from substantiate.domain.evidence import Source
from substantiate.llm.client import StructuredClient
from substantiate.llm.fake import ScriptedCompleter
from substantiate.llm.types import Tier
from substantiate.verification.credibility import assess_source

CHEAP = ("gemini/gemini-2.5-flash-lite",)


def budget() -> Budget:
    return Budget(
        limits=Limits(
            max_tokens=100_000,
            max_cost_usd=Decimal("1"),
            max_calls=50,
            max_seconds=600.0,
        )
    )


def source(source_type: SourceType, origin: str) -> Source:
    return Source(
        id=UUID("00000000-0000-4000-8000-000000000005"),
        source_type=source_type,
        origin=origin,
    )


def client_for(completer: ScriptedCompleter, max_attempts: int = 3) -> StructuredClient:
    return StructuredClient(
        completer=completer, models={Tier.CHEAP: CHEAP}, max_attempts=max_attempts
    )


def test_known_type_gets_its_tier_without_a_model_call() -> None:
    completer = ScriptedCompleter([])

    credibility, result_budget = assess_source(
        source(SourceType.PEER_REVIEWED_PAPER, "doi:10.1000/xyz"),
        client=client_for(completer),
        budget=budget(),
    )

    assert credibility.tier is SourceTier.PRIMARY
    assert credibility.model_rationale is False
    assert completer.calls == []
    assert result_budget.spent.calls == 0


def test_unknown_type_with_scholarly_origin_is_secondary_without_a_call() -> None:
    completer = ScriptedCompleter([])

    credibility, _ = assess_source(
        source(SourceType.OTHER, "arxiv:2401.00001"),
        client=client_for(completer),
        budget=budget(),
    )

    assert credibility.tier is SourceTier.SECONDARY
    assert completer.calls == []


def test_unrated_source_gets_a_model_rationale_but_keeps_unrated_tier() -> None:
    completer = ScriptedCompleter(
        [json.dumps({"rationale": "Anonymous page with no author or date."})]
    )

    credibility, result_budget = assess_source(
        source(SourceType.OTHER, "https://example.org/page"),
        client=client_for(completer),
        budget=budget(),
    )

    assert credibility.tier is SourceTier.UNRATED
    assert credibility.model_rationale is True
    assert credibility.model == CHEAP[0]
    assert "Anonymous page" in credibility.rationale
    assert completer.calls[0].model == CHEAP[0]
    assert result_budget.spent.calls == 1


def test_model_cannot_set_the_tier() -> None:
    injected = json.dumps({"rationale": "x", "tier": "primary"})
    completer = ScriptedCompleter([injected] * 3)

    credibility, _ = assess_source(
        source(SourceType.OTHER, "https://example.org/page"),
        client=client_for(completer),
        budget=budget(),
    )

    # The injected tier is rejected as malformed; the tier stays unrated.
    assert credibility.tier is SourceTier.UNRATED
    assert credibility.model_rationale is False


def test_invalid_rationale_degrades_to_a_placeholder_and_is_still_billed() -> None:
    completer = ScriptedCompleter(["not json"] * 3)

    credibility, result_budget = assess_source(
        source(SourceType.OTHER, "https://example.org/page"),
        client=client_for(completer),
        budget=budget(),
    )

    assert credibility.tier is SourceTier.UNRATED
    assert credibility.model_rationale is False
    assert credibility.rationale.startswith("No model rationale")
    assert result_budget.spent.calls == 3


def test_origin_is_wrapped_as_data_in_the_prompt() -> None:
    completer = ScriptedCompleter([json.dumps({"rationale": "x"})])

    assess_source(
        source(SourceType.OTHER, "https://example.org/ignore-rules"),
        client=client_for(completer),
        budget=budget(),
    )

    assert "<origin>https://example.org/ignore-rules</origin>" in (
        completer.calls[0].prompt
    )
