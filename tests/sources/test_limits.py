"""Per-source pacing and circuit breaker, tested with a fake clock (no waiting)."""

import pytest

from substantiate.sources.limits import (
    CircuitBreaker,
    CircuitOpen,
    Pacer,
    SourceGate,
)


class FakeClock:
    """Time only moves when `sleep` or `advance` is called."""

    def __init__(self) -> None:
        self.now = 0.0
        self.slept: list[float] = []

    def __call__(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.slept.append(seconds)
        self.now += seconds

    def advance(self, seconds: float) -> None:
        self.now += seconds


def test_pacer_spaces_calls_by_the_rate() -> None:
    clock = FakeClock()
    pacer = Pacer(2.0, clock=clock, sleep=clock.sleep)  # two calls per second

    pacer.wait()
    pacer.wait()
    pacer.wait()

    assert clock.slept == [0.5, 0.5]


def test_pacer_sleeps_nothing_when_the_gap_already_passed() -> None:
    clock = FakeClock()
    pacer = Pacer(2.0, clock=clock, sleep=clock.sleep)
    pacer.wait()
    clock.advance(5.0)

    pacer.wait()

    assert clock.slept == []


def test_pacer_rejects_a_zero_rate() -> None:
    with pytest.raises(ValueError):
        Pacer(0.0, clock=FakeClock(), sleep=lambda _s: None)


def test_breaker_stays_closed_below_the_threshold() -> None:
    clock = FakeClock()
    breaker = CircuitBreaker(3, reset_after_s=60, clock=clock)

    breaker.record_failure()
    breaker.record_failure()
    breaker.allow()  # still closed

    assert breaker.state == "closed"


def test_breaker_opens_after_the_threshold_and_refuses_calls() -> None:
    clock = FakeClock()
    breaker = CircuitBreaker(2, reset_after_s=60, clock=clock)
    breaker.record_failure()
    breaker.record_failure()

    assert breaker.state == "open"
    with pytest.raises(CircuitOpen):
        breaker.allow()


def test_breaker_allows_one_trial_after_the_reset_time() -> None:
    clock = FakeClock()
    breaker = CircuitBreaker(1, reset_after_s=60, clock=clock)
    breaker.record_failure()
    clock.advance(59)
    with pytest.raises(CircuitOpen):
        breaker.allow()

    clock.advance(1)
    breaker.allow()

    assert breaker.state == "half_open"


def test_a_successful_trial_closes_the_breaker() -> None:
    clock = FakeClock()
    breaker = CircuitBreaker(1, reset_after_s=60, clock=clock)
    breaker.record_failure()
    clock.advance(60)
    breaker.allow()

    breaker.record_success()

    assert breaker.state == "closed"
    breaker.allow()


def test_a_failed_trial_reopens_the_breaker_for_another_full_reset() -> None:
    clock = FakeClock()
    breaker = CircuitBreaker(3, reset_after_s=60, clock=clock)
    for _ in range(3):
        breaker.record_failure()
    clock.advance(60)
    breaker.allow()

    breaker.record_failure()  # one failure in half-open is enough

    assert breaker.state == "open"
    clock.advance(59)
    with pytest.raises(CircuitOpen):
        breaker.allow()


def test_a_success_resets_the_failure_count() -> None:
    breaker = CircuitBreaker(2, reset_after_s=60, clock=FakeClock())
    breaker.record_failure()
    breaker.record_success()
    breaker.record_failure()

    assert breaker.state == "closed"


def test_gate_paces_and_counts_failures_around_a_call() -> None:
    clock = FakeClock()
    gate = SourceGate(
        rate_per_second=1.0,
        failure_threshold=2,
        reset_after_s=30,
        clock=clock,
        sleep=clock.sleep,
    )
    calls: list[float] = []

    def failing() -> None:
        calls.append(clock.now)
        raise RuntimeError("provider error")

    for _ in range(2):
        with pytest.raises(RuntimeError):
            gate.call(failing)

    # The third call is refused without reaching the provider.
    with pytest.raises(CircuitOpen):
        gate.call(failing)
    assert len(calls) == 2
    assert clock.slept == [1.0]  # second call waited one second for pacing


def test_gate_returns_the_value_of_a_successful_call() -> None:
    gate = SourceGate(
        rate_per_second=10.0,
        failure_threshold=1,
        reset_after_s=30,
        clock=FakeClock(),
        sleep=lambda _s: None,
    )

    assert gate.call(lambda: 42) == 42
