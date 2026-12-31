"""Completer that reuses a finished paid call's reply on a re-run (ADR 0024, 7.4).

A worker that dies in the middle of a node loses that node's spend record, because
the budget only reaches the saved state when the node returns. When the job runs
again, the node makes the same calls. Those calls are answered from the cache, so
the provider is not billed twice. The cached usage is charged to the budget as
normal, so the run's recorded spend counts each call once.

The cache key is `request_key`: the concrete model, prompt, schema, token cap and
images. Same inputs, same key.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Protocol

from pydantic import BaseModel

from substantiate.domain.budget import Usage
from substantiate.llm.replay import request_key
from substantiate.llm.types import Completer, RawCompletion


class CallStore(Protocol):
    def get(self, key: str) -> dict[str, Any] | None: ...

    def put(self, key: str, payload: dict[str, Any]) -> None: ...


@dataclass(frozen=True)
class DurableCompleter:
    """Wraps a completer. Put it outside the retrying completer, so a retry that
    succeeds is cached once, as the reply the run used."""

    inner: Completer
    store: CallStore

    def complete(
        self,
        *,
        model: str,
        prompt: str,
        schema: type[BaseModel],
        max_output_tokens: int,
        images: Sequence[bytes] = (),
    ) -> RawCompletion:
        key = request_key(
            model=model,
            prompt=prompt,
            schema=schema,
            max_output_tokens=max_output_tokens,
            images=images,
        )
        cached = self.store.get(key)
        if cached is not None:
            return RawCompletion(
                text=str(cached["text"]),
                usage=Usage.model_validate(cached["usage"]),
            )
        raw = self.inner.complete(
            model=model,
            prompt=prompt,
            schema=schema,
            max_output_tokens=max_output_tokens,
            images=images,
        )
        self.store.put(
            key,
            {"text": raw.text, "usage": raw.usage.model_dump(mode="json")},
        )
        return raw
