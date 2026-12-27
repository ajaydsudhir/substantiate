import base64
from collections.abc import Mapping, Sequence
from decimal import Decimal

import litellm
from pydantic import BaseModel

from substantiate.domain.budget import Usage
from substantiate.llm.keys import provider_of, redact
from substantiate.llm.types import LLMError, RawCompletion, TransientError

# Failures a retry can fix: rate limits, timeouts, dropped connections, 5xx.
_TRANSIENT_ERRORS = (
    litellm.RateLimitError,
    litellm.Timeout,
    litellm.APIConnectionError,
    litellm.ServiceUnavailableError,
    litellm.InternalServerError,
)


_IMAGE_MIME = {b"\x89PNG\r\n\x1a\n": "image/png", b"\xff\xd8\xff": "image/jpeg"}


def _content(prompt: str, images: Sequence[bytes]) -> str | list[dict[str, object]]:
    """Plain text when there are no images; otherwise text plus data-URI images.

    Only PNG and JPEG are accepted, detected from the file signature.
    """
    if not images:
        return prompt
    parts: list[dict[str, object]] = [{"type": "text", "text": prompt}]
    for image in images:
        mime = next(
            (m for sig, m in _IMAGE_MIME.items() if image.startswith(sig)), None
        )
        if mime is None:
            raise ValueError("only PNG and JPEG images are supported")
        data = base64.b64encode(image).decode("ascii")
        parts.append(
            {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{data}"}}
        )
    return parts


class LiteLLMCompleter:
    """Completer backed by LiteLLM. The only module that imports litellm.

    LiteLLM's own budget and retry settings are not used; both live in our code
    (see ADR 0003).
    """

    def __init__(
        self,
        *,
        timeout_seconds: float = 60,
        api_keys: Mapping[str, str] | None = None,
    ) -> None:
        self._timeout_seconds = timeout_seconds
        # Provider -> key for this run only. Without one, LiteLLM reads the environment.
        self._api_keys = dict(api_keys or {})

    def _redacted(self, message: str) -> str:
        return redact(message, self._api_keys.values())

    def complete(
        self,
        *,
        model: str,
        prompt: str,
        schema: type[BaseModel],
        max_output_tokens: int,
        images: Sequence[bytes] = (),
    ) -> RawCompletion:
        key = self._api_keys.get(provider_of(model))
        try:
            response = litellm.completion(
                model=model,
                messages=[{"role": "user", "content": _content(prompt, images)}],
                response_format=schema,
                max_tokens=max_output_tokens,
                timeout=self._timeout_seconds,
                **({"api_key": key} if key else {}),
            )
        except _TRANSIENT_ERRORS as error:
            message = f"{model}: {type(error).__name__}: {error}"
            raise TransientError(self._redacted(message)) from error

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
            raise LLMError(self._redacted(f"no price for {model}: {error}")) from error

        return RawCompletion(
            text=response.choices[0].message.content or "",
            usage=Usage(
                tokens=usage.total_tokens,
                cost_usd=Decimal(str(cost)),
            ),
        )
