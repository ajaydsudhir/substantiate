import time
from collections.abc import Mapping, Sequence

import structlog
from pydantic import BaseModel, ValidationError

from substantiate.domain.budget import Budget, Usage
from substantiate.llm.types import (
    Completer,
    LLMResult,
    MalformedOutputError,
    Tier,
    TransientError,
    UnknownTierError,
)


def parse_output[T: BaseModel](text: str, schema: type[T]) -> T:
    """Validate a provider reply against the schema. Invalid JSON also fails."""
    try:
        return schema.model_validate_json(text)
    except ValidationError as error:
        # Field path and error type only, never the reply text (it may hold content).
        problems = "; ".join(
            f"{'.'.join(str(p) for p in e['loc']) or 'root'}: {e['type']}"
            for e in error.errors()
        )
        raise MalformedOutputError(
            f"reply does not match {schema.__name__}: {problems}"
        ) from error


log = structlog.get_logger()

# Rough token estimate for the pre-call check. English text is about four
# characters per token. The estimate is conservative and is not used for billing.
CHARS_PER_TOKEN = 4
IMAGE_TOKEN_ESTIMATE = 2000  # a guess for the pre-call check only


class StructuredClient:
    """LLMClient that maps a tier to models and returns validated output.

    Within one model, a reply that fails validation is sent again, up to
    `max_attempts` calls in total. If a model fails with a TransientError, the
    next model for the tier is tried. Every attempt is charged to the budget.
    """

    def __init__(
        self,
        *,
        completer: Completer,
        models: Mapping[Tier, Sequence[str]],
        max_output_tokens: int = 1024,
        max_attempts: int = 3,
    ) -> None:
        if max_attempts < 1:
            raise ValueError("max_attempts must be at least 1")
        self._completer = completer
        self._models = models
        self._max_output_tokens = max_output_tokens
        self._max_attempts = max_attempts

    def generate[T: BaseModel](
        self,
        *,
        prompt: str,
        schema: type[T],
        tier: Tier,
        budget: Budget,
        images: Sequence[bytes] = (),
    ) -> LLMResult[T]:
        candidates = self._models.get(tier)
        if not candidates:
            raise UnknownTierError(f"no models configured for tier '{tier}'")

        last_error: TransientError | None = None
        for model in candidates:
            try:
                return self._generate_with(
                    tier=tier,
                    model=model,
                    prompt=prompt,
                    schema=schema,
                    budget=budget,
                    images=images,
                )
            except TransientError as error:
                last_error = error
        assert last_error is not None  # candidates is not empty
        raise last_error

    def _generate_with[T: BaseModel](
        self,
        *,
        tier: Tier,
        model: str,
        prompt: str,
        schema: type[T],
        budget: Budget,
        images: Sequence[bytes] = (),
    ) -> LLMResult[T]:
        # Images cost tokens the text length does not show. The guess is only
        # for the pre-call check; the provider's usage replaces it after the call.
        estimate = Usage(
            tokens=len(prompt) // CHARS_PER_TOKEN
            + IMAGE_TOKEN_ESTIMATE * len(images)
            + self._max_output_tokens,
            calls=1,
        )
        spent = Usage()
        last_error: MalformedOutputError | None = None
        for _ in range(self._max_attempts):
            # Refuse before sending if the estimate would cross a limit.
            budget.charge(estimate)
            started = time.monotonic()
            raw = self._completer.complete(
                model=model,
                prompt=prompt,
                schema=schema,
                max_output_tokens=self._max_output_tokens,
                images=images,
            )
            attempt = raw.usage + Usage(calls=1, seconds=time.monotonic() - started)
            # Logged before the budget check, so a call that crosses the limit is
            # still recorded. Malformed replies are logged too: providers bill them.
            log.info(
                "llm_attempt",
                tier=str(tier),
                model=model,
                tokens=attempt.tokens,
                cost_usd=str(attempt.cost_usd),
                seconds=round(attempt.seconds, 3),
            )
            # Charge the actual usage. This raises if the call crossed a limit,
            # so the output of an over-budget call is never returned.
            budget = budget.charge(attempt)
            spent = spent + attempt
            try:
                output = parse_output(raw.text, schema)
            except MalformedOutputError as error:
                last_error = error
                continue
            return LLMResult(output=output, model=model, usage=spent, budget=budget)

        assert last_error is not None  # the loop ran at least once
        raise MalformedOutputError(
            f"no valid {schema.__name__} after {self._max_attempts} attempts: "
            f"{last_error}",
            usage=spent,
        ) from last_error
