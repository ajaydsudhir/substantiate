import pytest

from substantiate.retrieval.providers.base import (
    CreditCap,
    CreditCapExceeded,
    IntervalLimiter,
)


def test_charges_up_to_the_cap_and_then_refuses() -> None:
    cap = CreditCap(3)

    cap.charge(1)
    cap.charge(2)

    assert cap.spent == 3
    assert cap.remaining == 0
    with pytest.raises(CreditCapExceeded):
        cap.charge(1)
    assert cap.spent == 3  # a refused charge is not recorded


def test_refused_charge_names_the_numbers() -> None:
    cap = CreditCap(1)

    with pytest.raises(CreditCapExceeded, match="above the cap of 1"):
        cap.charge(2)


def test_negative_cap_and_charge_are_rejected() -> None:
    with pytest.raises(ValueError):
        CreditCap(-1)
    with pytest.raises(ValueError):
        CreditCap(1).charge(-1)


class FakeClock:
    def __init__(self) -> None:
        self.now = 100.0
        self.sleeps: list[float] = []

    def clock(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds


def test_first_call_does_not_wait() -> None:
    fake = FakeClock()
    limiter = IntervalLimiter(3.0, clock=fake.clock, sleep=fake.sleep)

    limiter.wait()

    assert fake.sleeps == []


def test_second_call_waits_for_the_rest_of_the_interval() -> None:
    fake = FakeClock()
    limiter = IntervalLimiter(3.0, clock=fake.clock, sleep=fake.sleep)
    limiter.wait()
    fake.now += 1.0  # one second of work since the last call

    limiter.wait()

    assert fake.sleeps == [pytest.approx(2.0)]


def test_no_wait_when_the_interval_has_already_passed() -> None:
    fake = FakeClock()
    limiter = IntervalLimiter(3.0, clock=fake.clock, sleep=fake.sleep)
    limiter.wait()
    fake.now += 10.0

    limiter.wait()

    assert fake.sleeps == []


def test_negative_interval_is_rejected() -> None:
    with pytest.raises(ValueError):
        IntervalLimiter(-1.0)
