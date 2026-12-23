import json
from decimal import Decimal

from substantiate.domain.budget import Budget, Limits
from substantiate.domain.enums import RelationshipType
from substantiate.evaluation.claim_pairs import LabelledPair
from substantiate.llm.client import StructuredClient
from substantiate.llm.fake import ScriptedCompleter
from substantiate.llm.types import Tier
from substantiate.verification.calibration import Outcome
from substantiate.verification.comparison import (
    evaluate_candidate,
    render_markdown,
    supported_rates,
)


def budget() -> Budget:
    return Budget(
        limits=Limits(
            max_tokens=1_000_000,
            max_cost_usd=Decimal("10"),
            max_calls=1000,
            max_seconds=3600.0,
        )
    )


def pair(pair_id: str, gold: RelationshipType) -> LabelledPair:
    return LabelledPair(
        dataset="fixture",
        pair_id=pair_id,
        claim=f"claim {pair_id}",
        gold=gold,
        source_label="x",
        lossy=False,
        evidence_kind="text",
        evidence_ref=pair_id,
        evidence_text="evidence",
    )


def reply(label: str) -> str:
    return json.dumps({"relationship_type": label, "explanation": "quote"})


def test_strict_and_lenient_readings_differ_by_partial_support() -> None:
    outcomes = [
        Outcome("1", RelationshipType.SUPPORTS, RelationshipType.SUPPORTS, False),
        Outcome(
            "2", RelationshipType.SUPPORTS, RelationshipType.PARTIALLY_SUPPORTS, False
        ),
        Outcome("3", RelationshipType.CONTRADICTS, RelationshipType.CONTRADICTS, False),
        Outcome("4", RelationshipType.CONTRADICTS, None, False),
    ]
    strict, lenient = supported_rates(outcomes)
    assert strict == 0.25
    assert lenient == 0.5


def test_each_candidate_uses_only_its_own_model() -> None:
    completer = ScriptedCompleter([reply("supports")])
    client = StructuredClient(
        completer=completer, models={Tier.CHEAP: ("openai/gpt-6-luna",)}
    )

    result = evaluate_candidate(
        "openai/gpt-6-luna",
        client,
        {"fixture": [pair("p1", RelationshipType.SUPPORTS)]},
        budget=budget(),
    )

    assert {c.model for c in completer.calls} == {"openai/gpt-6-luna"}
    assert result.reports["fixture"].macro_f1 == 1.0
    assert result.calls == 1


def test_failures_are_visible_in_the_comparison() -> None:
    completer = ScriptedCompleter(["bad", "bad", "bad"])
    client = StructuredClient(
        completer=completer, models={Tier.CHEAP: ("gemini/gemini-2.5-flash-lite",)}
    )

    result = evaluate_candidate(
        "gemini/gemini-2.5-flash-lite",
        client,
        {"fixture": [pair("p1", RelationshipType.SUPPORTS)]},
        budget=budget(),
    )

    assert result.reports["fixture"].failed == 1
    assert result.strict_supported["fixture"] == 0.0


def test_markdown_names_model_prompt_and_both_readings() -> None:
    completer = ScriptedCompleter([reply("partially_supports")])
    client = StructuredClient(
        completer=completer, models={Tier.CHEAP: ("gemini/gemini-2.5-flash-lite",)}
    )
    result = evaluate_candidate(
        "gemini/gemini-2.5-flash-lite",
        client,
        {"fixture": [pair("p1", RelationshipType.SUPPORTS)]},
        budget=budget(),
    )

    table = render_markdown([result])

    assert "### fixture" in table
    assert "gemini/gemini-2.5-flash-lite" in table
    assert "verify-v1" in table
    assert "| 0.000 | 1.000 |" in table  # strict 0, lenient 1 for one partial verdict
