import pytest

from substantiate.llm.keys import (
    MissingKeyError,
    configured_providers,
    redact,
    usable_tiers,
)
from substantiate.llm.types import Tier

TIERS = {
    Tier.CHEAP: ("openai/cheap-model",),
    Tier.STRONG: ("anthropic/strong-model", "openai/cheap-model"),
    Tier.VISION: ("gemini/vision-model",),
}


def test_a_key_in_the_request_makes_its_models_usable() -> None:
    usable = usable_tiers(
        TIERS, {"openai": "sk-x", "anthropic": "ak-x", "gemini": "gk"}, frozenset()
    )

    assert usable == TIERS


def test_a_key_in_the_environment_counts_like_a_request_key() -> None:
    usable = usable_tiers(TIERS, {}, frozenset({"openai", "anthropic", "gemini"}))

    assert usable == TIERS


def test_models_without_a_key_are_dropped_from_a_tier() -> None:
    usable = usable_tiers(TIERS, {"openai": "sk-x", "gemini": "gk"}, frozenset())

    assert usable[Tier.STRONG] == ("openai/cheap-model",)


def test_a_tier_with_no_usable_model_stops_before_any_call() -> None:
    with pytest.raises(MissingKeyError) as raised:
        usable_tiers(TIERS, {"openai": "sk-x"}, frozenset())

    assert str(raised.value) == (
        "missing key: set GEMINI_API_KEY in the request or in .env"
    )


def test_the_missing_key_message_holds_no_key_value() -> None:
    with pytest.raises(MissingKeyError) as raised:
        usable_tiers(TIERS, {"openai": "sk-SECRET-VALUE"}, frozenset())

    assert "SECRET-VALUE" not in str(raised.value)


def test_configured_providers_read_the_environment_variable_names() -> None:
    environ = {"OPENAI_API_KEY": "sk-x", "GEMINI_API_KEY": ""}

    assert configured_providers(environ) == frozenset({"openai"})


def test_redact_removes_every_secret_value() -> None:
    text = "401 for key sk-SECRET-1 and ak-SECRET-2"

    assert redact(text, ["sk-SECRET-1", "ak-SECRET-2", ""]) == (
        "401 for key [redacted] and [redacted]"
    )
