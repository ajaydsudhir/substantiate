"""The LLM gateway uses only the providers its data class approves (O3)."""

from decimal import Decimal

import pytest
from pydantic import BaseModel

from substantiate.domain.budget import Budget, Limits
from substantiate.ingestion.classify import APPROVED_PROVIDERS, DataClass
from substantiate.llm.client import StructuredClient
from substantiate.llm.fake import ScriptedCompleter
from substantiate.llm.guards import ProviderRefused
from substantiate.llm.types import Tier, TransientError

BUDGET = Budget(
    limits=Limits(
        max_tokens=10_000,
        max_cost_usd=Decimal("1"),
        max_calls=10,
        max_seconds=600,
    )
)
REPLY = '{"label": "supports", "reason": "quoted"}'


class Verdict(BaseModel):
    label: str
    reason: str


SENSITIVE = APPROVED_PROVIDERS[DataClass.SENSITIVE_PERSONAL]


def _client(
    models: dict[Tier, tuple[str, ...]], *replies: str | Exception
) -> tuple[StructuredClient, ScriptedCompleter]:
    completer = ScriptedCompleter(list(replies))
    return StructuredClient(completer=completer, models=models), completer


def test_without_a_policy_every_configured_model_is_a_candidate() -> None:
    client, completer = _client({Tier.CHEAP: ("gemini/a", "openai/b")}, REPLY)

    result = client.generate(prompt="p", schema=Verdict, tier=Tier.CHEAP, budget=BUDGET)

    assert result.model == "gemini/a"
    assert [call.model for call in completer.calls] == ["gemini/a"]


def test_a_sensitive_call_skips_an_unlisted_provider_and_uses_an_approved_model() -> (
    None
):
    client, completer = _client({Tier.CHEAP: ("unlisted/a", "openai/b")}, REPLY)

    result = client.generate(
        prompt="p",
        schema=Verdict,
        tier=Tier.CHEAP,
        budget=BUDGET,
        allowed_providers=SENSITIVE,
    )

    assert result.model == "openai/b"
    assert [call.model for call in completer.calls] == ["openai/b"]


def test_no_approved_model_is_refused_before_any_call() -> None:
    client, completer = _client({Tier.CHEAP: ("unlisted/a",)}, REPLY)

    with pytest.raises(ProviderRefused):
        client.generate(
            prompt="p",
            schema=Verdict,
            tier=Tier.CHEAP,
            budget=BUDGET,
            allowed_providers=SENSITIVE,
        )

    assert completer.calls == []


def test_a_refusal_is_not_retried_as_a_transient_error() -> None:
    assert not issubclass(ProviderRefused, TransientError)


def test_the_policy_also_applies_to_the_fallback_model() -> None:
    # Anthropic fails transiently; the fallback is a provider not on the list.
    client, completer = _client(
        {Tier.STRONG: ("anthropic/x", "unlisted/y")},
        TransientError("provider busy"),
    )

    with pytest.raises(TransientError):
        client.generate(
            prompt="p",
            schema=Verdict,
            tier=Tier.STRONG,
            budget=BUDGET,
            allowed_providers=SENSITIVE,
        )

    assert [call.model for call in completer.calls] == ["anthropic/x"]
