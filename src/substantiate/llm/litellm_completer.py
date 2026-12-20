from decimal import Decimal

import litellm
from pydantic import BaseModel

from substantiate.domain.budget import Usage
from substantiate.llm.types import LLMError, RawCompletion, TransientError

# Failures a retry can fix: rate limits, timeouts, dropped connections, 5xx.
_TRANSIENT_ERRORS = (
    litellm.RateLimitError,
    litellm.Timeout,
    litellm.APIConnectionError,
    litellm.ServiceUnavailableError,
    litellm.InternalServerError,
)


class LiteLLMCompleter:
    """Completer backed by LiteLLM. The only module that imports litellm.

    LiteLLM's own budget and retry settings are not used; both live in our code
    (see ADR 0003).
    """

    def __init__(self, *, timeout_seconds: float = 60) -> None:
        self._timeout_seconds = timeout_seconds

    def complete(
        self,
        *,
        model: str,
        prompt: str,
        schema: type[BaseModel],
        max_output_tokens: int,
    ) -> RawCompletion:
        try:
            response = litellm.completion(
                model=model,
                messages=[{"role": "user", "content": prompt}],
                response_format=schema,
                max_tokens=max_output_tokens,
                timeout=self._timeout_seconds,
            )
        except _TRANSIENT_ERRORS as error:
            raise TransientError(f"{model}: {type(error).__name__}: {error}") from error

        # completion() is typed as ModelResponse or a streaming wrapper.
        if not isinstance(response, litellm.ModelResponse):
            raise LLMError(f"unexpected response type {type(response).__name__}")

        # ty cannot see the usage attribute; the spike reads it the same way.
        usage = getattr(response, "usage", None)
        if usage is None:
            # Without token counts the budget cannot be enforced, so fail here.
            raise LLMError(f"{model} reported no token usage")
        try:
            cost = litellm.completion_cost(completion_response=response)
        except Exception as error:
            raise LLMError(f"no price for {model}: {error}") from error

        return RawCompletion(
            text=response.choices[0].message.content or "",
            usage=Usage(
                tokens=usage.total_tokens,
                cost_usd=Decimal(str(cost)),
            ),
        )
