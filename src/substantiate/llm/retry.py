from collections.abc import Sequence

from pydantic import BaseModel
from tenacity import (
    Retrying,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)
from tenacity.wait import WaitBaseT

from substantiate.llm.types import Completer, RawCompletion, TransientError


class RetryingCompleter:
    """Retries transient provider failures with exponential backoff.

    Only TransientError is retried. Other errors and malformed replies pass
    through at once. When attempts run out, the last TransientError is raised,
    and StructuredClient may then try the tier's next model.
    """

    def __init__(
        self,
        inner: Completer,
        *,
        max_attempts: int = 3,
        wait: WaitBaseT | None = None,
    ) -> None:
        self._inner = inner
        self._retrying = Retrying(
            retry=retry_if_exception_type(TransientError),
            stop=stop_after_attempt(max_attempts),
            wait=wait or wait_exponential(multiplier=1, min=1, max=20),
            reraise=True,
        )

    def complete(
        self,
        *,
        model: str,
        prompt: str,
        schema: type[BaseModel],
        max_output_tokens: int,
        images: Sequence[bytes] = (),
    ) -> RawCompletion:
        return self._retrying(
            self._inner.complete,
            model=model,
            prompt=prompt,
            schema=schema,
            max_output_tokens=max_output_tokens,
            images=images,
        )
