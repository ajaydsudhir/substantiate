import json
from decimal import Decimal

import pytest

from substantiate.agents.writer import draft_body
from substantiate.domain.budget import Budget, Limits
from substantiate.domain.enums import AnswerStatus
from substantiate.llm.client import StructuredClient
from substantiate.llm.fake import ScriptedCompleter
from substantiate.llm.types import Tier
from substantiate.verification.answer import (
    STATEMENTS,
    SupportedClaim,
    compose,
)

STRONG = ("anthropic/claude-haiku-5-5",)


def budget() -> Budget:
    return Budget(
        limits=Limits(
            max_tokens=100_000,
            max_cost_usd=Decimal("1"),
            max_calls=50,
            max_seconds=600.0,
        )
    )


@pytest.mark.parametrize("status", list(AnswerStatus))
def test_every_status_has_a_fixed_statement(status: AnswerStatus) -> None:
    text = compose(status, "The model is open.", gaps=())
    assert text.startswith(STATEMENTS[status])


def test_none_status_hides_the_body() -> None:
    text = compose(AnswerStatus.NONE, "Invented answer.", gaps=())
    assert "Invented answer." not in text
    assert text == STATEMENTS[AnswerStatus.NONE]


def test_limited_status_shows_the_body_and_the_gaps() -> None:
    text = compose(
        AnswerStatus.LIMITED,
        "Tool X supports JSON.",
        gaps=("no source for the free tier",),
    )
    assert "Tool X supports JSON." in text
    assert "Gaps:\n- no source for the free tier" in text


def test_statements_do_not_claim_more_than_the_status() -> None:
    assert "Verified" not in STATEMENTS[AnswerStatus.LIMITED]
    assert "Verified" not in STATEMENTS[AnswerStatus.UNRELIABLE]


def test_draft_uses_only_the_supported_claims_on_the_strong_tier() -> None:
    reply = {"sentences": [{"text": "Yes, it does.", "claim_labels": ["C1"]}]}
    completer = ScriptedCompleter([json.dumps(reply)])
    client = StructuredClient(completer=completer, models={Tier.STRONG: STRONG})

    result = draft_body(
        "Does tool X support JSON?",
        [SupportedClaim("Tool X supports JSON output.", ("It accepts JSON output.",))],
        client=client,
        budget=budget(),
    )

    assert result.output.sentences[0].text == "Yes, it does."
    assert result.output.sentences[0].claim_labels == ["C1"]
    assert completer.calls[0].model == STRONG[0]
    prompt = completer.calls[0].prompt
    assert "C1: Tool X supports JSON output." in prompt
    assert "<excerpt>It accepts JSON output.</excerpt>" in prompt


def test_draft_refuses_to_run_without_supported_claims() -> None:
    completer = ScriptedCompleter([])
    client = StructuredClient(completer=completer, models={Tier.STRONG: STRONG})

    with pytest.raises(ValueError, match="no supported claims"):
        draft_body("q", [], client=client, budget=budget())
    assert completer.calls == []
