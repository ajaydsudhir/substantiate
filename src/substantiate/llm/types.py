from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol

from pydantic import BaseModel

from substantiate.domain.budget import Budget, Usage


class Tier(StrEnum):
    """Cost tiers from architecture section 7. Each maps to models in tiers.yaml."""

    LOCAL = "local"
    CHEAP = "cheap"
    VISION = "vision"
    STRONG = "strong"


@dataclass(frozen=True)
class RawCompletion:
    """Text returned by one provider call, before it is parsed into a schema."""

    text: str
    usage: Usage


@dataclass(frozen=True)
class LLMResult[T: BaseModel]:
    output: T
    model: str
    usage: Usage
    budget: Budget


class LLMError(Exception):
    """A model call failed in a way the caller must handle.

    `usage` and `budget` hold what was spent before the failure, so the caller can
    keep the spending exact. `budget` is None when nothing was measured.
    """

    def __init__(
        self,
        message: str = "",
        *,
        usage: Usage | None = None,
        budget: Budget | None = None,
    ) -> None:
        super().__init__(message)
        self.usage = usage or Usage()
        self.budget = budget


class MalformedOutputError(LLMError):
    """The reply did not validate against the requested schema, on every attempt."""


class TransientError(LLMError):
    """A failure worth retrying: rate limit, timeout, dropped connection."""


class UnknownTierError(LLMError):
    """The tier is not in the tier configuration."""


class Completer(Protocol):
    """One provider call with no parsing, retry or budget logic.

    Record and replay sit at this level, because a cache key must include the
    concrete model id, which only the tier mapping knows.
    """

    def complete(
        self,
        *,
        model: str,
        prompt: str,
        schema: type[BaseModel],
        max_output_tokens: int,
        images: Sequence[bytes] = (),
    ) -> RawCompletion: ...


class LLMClient(Protocol):
    """Gateway used by the rest of the application."""

    def generate[T: BaseModel](
        self,
        *,
        prompt: str,
        schema: type[T],
        tier: Tier,
        budget: Budget,
        images: Sequence[bytes] = (),
        allowed_providers: frozenset[str] | None = None,
    ) -> LLMResult[T]: ...
