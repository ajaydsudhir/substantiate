"""Provider keys: which key a model call uses, and the check before any call.

A key comes from the request (for that run only) or from the process environment
(.env). It is never stored, logged or traced: `usable_tiers` returns model names only,
and `redact` removes key values from provider error text.
"""

from collections.abc import Iterable, Mapping
from typing import Final

from substantiate.llm.types import Tier

# Provider prefix in a model id (openai/..., anthropic/..., gemini/...) -> the
# environment variable LiteLLM reads when no key is passed.
PROVIDER_ENV: Final[Mapping[str, str]] = {
    "openai": "OPENAI_API_KEY",
    "anthropic": "ANTHROPIC_API_KEY",
    "gemini": "GEMINI_API_KEY",
}


# Base keys are mandatory (ADR 0022): every model provider and the web search key.
BASE_KEYS: Final[Mapping[str, str]] = {
    **PROVIDER_ENV,
    "tavily": "TAVILY_API_KEY",
}


class MissingKeyError(Exception):
    """No key for a tier. The message names the variables; it never holds a value."""

    def __init__(self, variables: Iterable[str]) -> None:
        self.variables = tuple(sorted(set(variables)))
        names = ", ".join(self.variables) or "a provider key"
        super().__init__(f"missing key: set {names} in the request or in .env")


def provider_of(model: str) -> str:
    return model.partition("/")[0]


def configured_providers(environ: Mapping[str, str]) -> frozenset[str]:
    """The providers whose key is set in the environment (.env)."""
    return frozenset(p for p, var in PROVIDER_ENV.items() if environ.get(var))


def missing_base_keys(
    supplied: Mapping[str, str], configured: frozenset[str]
) -> tuple[str, ...]:
    """Base-key variables with no value from the request, settings or environment.
    A fallback provider does not replace a missing base key."""
    available = frozenset(supplied) | configured
    return tuple(
        var for provider, var in BASE_KEYS.items() if provider not in available
    )


def usable_tiers(
    tiers: Mapping[Tier, tuple[str, ...]],
    supplied: Mapping[str, str],
    configured: frozenset[str],
) -> dict[Tier, tuple[str, ...]]:
    """Keep only the models whose provider has a key. A tier left with no model stops
    the run with MissingKeyError, before any model call."""
    available = frozenset(supplied) | configured
    usable: dict[Tier, tuple[str, ...]] = {}
    for tier, models in tiers.items():
        kept = tuple(m for m in models if provider_of(m) in available)
        if not kept:
            needed = (
                PROVIDER_ENV[provider_of(m)]
                for m in models
                if provider_of(m) in PROVIDER_ENV
            )
            raise MissingKeyError(needed)
        usable[tier] = kept
    return usable


def redact(text: str, secrets: Iterable[str]) -> str:
    """Replace each secret value in `text` so provider error text cannot leak it."""
    for secret in secrets:
        if secret:
            text = text.replace(secret, "[redacted]")
    return text
