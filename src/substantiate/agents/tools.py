"""Tool registry: a worker can call only the tools on its allow-list, within its bounds.

The registry counts every call as a step and every costly call (network or model)
as a call. Both counters are checked before the tool runs, so a bound is never
passed by one call. Tools are plain Python callables chosen in code; text from a
fetched page can never add a tool or change the allow-list.
"""

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from typing import Any

from substantiate.agents.interfaces import Bounds


class BoundExceeded(Exception):
    """A worker reached one of its limits. The worker stops and records a gap."""


class ToolNotAllowed(BoundExceeded):
    """The worker asked for a tool it was not given."""


class StepLimitExceeded(BoundExceeded):
    pass


class CallLimitExceeded(BoundExceeded):
    pass


@dataclass(frozen=True)
class Tool:
    fn: Callable[..., Any]
    costly: bool = False  # reaches the network or a model; counts against max_calls


class ToolRegistry:
    def __init__(
        self,
        tools: Mapping[str, Tool],
        *,
        allowed: Iterable[str],
        bounds: Bounds,
    ) -> None:
        allowed_set = frozenset(allowed)
        unknown = allowed_set - set(tools)
        if unknown:
            raise ValueError(f"allowed tools are not registered: {sorted(unknown)}")
        self._tools = dict(tools)
        self._allowed = allowed_set
        self._bounds = bounds
        self.steps = 0
        self.calls = 0

    def call(self, name: str, *args: Any, **kwargs: Any) -> Any:
        if name not in self._allowed:
            raise ToolNotAllowed(f"tool {name!r} is not allowed for this worker")
        tool = self._tools[name]
        if self.steps >= self._bounds.max_steps:
            raise StepLimitExceeded(f"step limit {self._bounds.max_steps} reached")
        if tool.costly and self.calls >= self._bounds.max_calls:
            raise CallLimitExceeded(f"call limit {self._bounds.max_calls} reached")
        self.steps += 1
        if tool.costly:
            self.calls += 1
        return tool.fn(*args, **kwargs)
