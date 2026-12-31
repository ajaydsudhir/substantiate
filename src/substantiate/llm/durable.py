"""Completer that reuses a finished paid call's reply on a re-run (ADR 0024, 7.4).

A worker that dies in the middle of a node loses that node's spend record, because
the budget only reaches the saved state when the node returns. When the job runs
again, the node makes the same calls. Those calls are answered from the cache, so
the provider is normally not billed twice (see the kill window below). The cached
usage is charged to the budget as normal, so the run's recorded spend counts each
call once.

The cache key is `request_key`: the concrete model, prompt, schema, token cap and
images. Same inputs, same key.

Kill window: the provider may bill a call and the process die before the reply is
cached. Before each paid call a marker is written under a derived key. On a
re-run, a marker with no reply means a call was lost. Its spend was never recorded,
so it is charged at `LOST_CALL_USAGE` (a conservative estimate) and the call is made
again. The provider may bill the repeat too, so recorded spend is an upper bound on
the true spend, never a lower one.
"""

import hashlib
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Protocol

from pydantic import BaseModel

from substantiate.domain.budget import Usage
from substantiate.llm.replay import request_key
from substantiate.llm.types import Completer, RawCompletion

# Charged for each call that was in flight when its worker died. It must be at
# least the largest single call the operator expects; a real cost cap per call does
# not exist yet.
LOST_CALL_USAGE = Usage(cost_usd=Decimal("0.05"), calls=1)


class CallStore(Protocol):
    def get(self, key: str) -> dict[str, Any] | None: ...

    def put(self, key: str, payload: dict[str, Any]) -> None: ...


def _pending_key(key: str) -> str:
    """A 64-character key for the marker. Storage keys are `String(64)`, so the marker
    is hashed rather than prefixed."""
    return hashlib.sha256(f"pending:{key}".encode()).hexdigest()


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
        pending_key = _pending_key(key)
        lost = self.store.get(pending_key) is not None
        self.store.put(pending_key, {"started": True})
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
        if lost:
            return RawCompletion(text=raw.text, usage=raw.usage + LOST_CALL_USAGE)
        return raw
