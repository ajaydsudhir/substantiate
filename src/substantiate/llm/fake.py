from collections import deque
from collections.abc import Sequence
from dataclasses import dataclass, field
from decimal import Decimal

from pydantic import BaseModel

from substantiate.domain.budget import Usage
from substantiate.llm.types import RawCompletion


@dataclass(frozen=True)
class CallRecord:
    model: str
    prompt: str
    schema_name: str
    max_output_tokens: int
    image_count: int = 0


@dataclass
class ScriptedCompleter:
    """Returns scripted replies in order, for tests. Makes no network call.

    An item in `replies` that is an exception is raised instead of returned, so
    tests can simulate provider failures.
    """

    replies: Sequence[str | Exception]
    default_usage: Usage = field(
        default_factory=lambda: Usage(tokens=10, cost_usd=Decimal("0.001"))
    )
    calls: list[CallRecord] = field(default_factory=list)
    _queue: deque[str | Exception] = field(init=False)

    def __post_init__(self) -> None:
        self._queue = deque(self.replies)

    def complete(
        self,
        *,
        model: str,
        prompt: str,
        schema: type[BaseModel],
        max_output_tokens: int,
        images: Sequence[bytes] = (),
    ) -> RawCompletion:
        self.calls.append(
            CallRecord(
                model=model,
                prompt=prompt,
                schema_name=schema.__name__,
                max_output_tokens=max_output_tokens,
                image_count=len(images),
            )
        )
        if not self._queue:
            raise RuntimeError("no scripted reply left")
        item = self._queue.popleft()
        if isinstance(item, Exception):
            raise item
        return RawCompletion(text=item, usage=self.default_usage)
