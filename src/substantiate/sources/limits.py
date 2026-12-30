"""Per-source pacing and circuit breaker.

A source's descriptor gives its rate limit. `SourceGate` spaces calls to that rate and
stops calling a source that keeps failing, so one broken provider cannot stall or spend
on every question. Clock and sleep are injectable, so the rules are tested without
waiting.
"""

import time
from collections.abc import Callable
from typing import Literal, TypeVar

T = TypeVar("T")
State = Literal["closed", "open", "half_open"]


class CircuitOpen(Exception):
    """The source failed too often recently; the call was not made."""


class Pacer:
    """Keeps at least 1 / rate seconds between calls to one source."""

    def __init__(
        self,
        rate_per_second: float,
        *,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        if rate_per_second <= 0:
            raise ValueError("rate_per_second must be positive")
        self._interval = 1.0 / rate_per_second
        self._clock = clock
        self._sleep = sleep
        self._last: float | None = None

    def wait(self) -> None:
        now = self._clock()
        if self._last is not None:
            remaining = self._interval - (now - self._last)
            if remaining > 0:
                self._sleep(remaining)
                now = self._clock()
        self._last = now


class CircuitBreaker:
    """Opens after `failure_threshold` failures in a row.

    While open, calls are refused. After `reset_after_s`, one trial call is allowed
    (half-open). A success closes the breaker; a failure in the trial reopens it for
    another full reset period.
    """

    def __init__(
        self,
        failure_threshold: int,
        *,
        reset_after_s: float,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if failure_threshold < 1:
            raise ValueError("failure_threshold must be at least 1")
        if reset_after_s < 0:
            raise ValueError("reset_after_s must not be negative")
        self._threshold = failure_threshold
        self._reset_after = reset_after_s
        self._clock = clock
        self._failures = 0
        self._state: State = "closed"
        self._opened_at = 0.0

    @property
    def state(self) -> State:
        return self._state

    def allow(self) -> None:
        """Raise CircuitOpen if a call must not be made now."""
        if self._state == "open":
            if self._clock() - self._opened_at < self._reset_after:
                raise CircuitOpen("source paused after repeated failures")
            self._state = "half_open"

    def record_success(self) -> None:
        self._failures = 0
        self._state = "closed"

    def record_failure(self) -> None:
        self._failures += 1
        if self._state == "half_open" or self._failures >= self._threshold:
            self._state = "open"
            self._opened_at = self._clock()


class SourceGate:
    """Paces and guards every call to one source: the breaker is checked first, then
    the pacer waits, then the call runs. Any exception counts as a failure."""

    def __init__(
        self,
        *,
        rate_per_second: float,
        failure_threshold: int,
        reset_after_s: float,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._pacer = Pacer(rate_per_second, clock=clock, sleep=sleep)
        self._breaker = CircuitBreaker(
            failure_threshold, reset_after_s=reset_after_s, clock=clock
        )

    def call(self, fn: Callable[[], T]) -> T:
        self._breaker.allow()
        self._pacer.wait()
        try:
            value = fn()
        except Exception:
            self._breaker.record_failure()
            raise
        self._breaker.record_success()
        return value
