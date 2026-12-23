from collections.abc import Callable

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine

from substantiate.api.app import create_app
from substantiate.api.security import RateLimiter

KEY_A = "k-test-client-a-0123456789"
KEY_B = "k-test-client-b-9876543210"


def _clock(values: list[float]) -> Callable[[], float]:
    iterator = iter(values)
    return lambda: next(iterator)


def test_window_allows_the_limit_then_refuses_with_retry_time() -> None:
    limiter = RateLimiter(limit=2, window_seconds=10, clock=_clock([0, 1, 2, 11]))

    assert limiter.hit("a") is None
    assert limiter.hit("a") is None
    assert limiter.hit("a") == pytest.approx(8.0)  # oldest hit leaves at t=10
    assert limiter.hit("a") is None  # the t=0 hit has aged out by t=11


def test_buckets_are_independent() -> None:
    limiter = RateLimiter(limit=1, window_seconds=60, clock=_clock([0, 0, 0]))

    assert limiter.hit("a") is None
    assert limiter.hit("b") is None
    assert limiter.hit("a") is not None


def test_one_key_over_its_limit_does_not_block_another(migrated_engine: Engine) -> None:
    app = create_app(
        migrated_engine, api_keys=frozenset({KEY_A, KEY_B}), rate_limit_per_minute=2
    )
    with TestClient(app) as client:
        a = {"X-API-Key": KEY_A}
        b = {"X-API-Key": KEY_B}
        assert client.post("/v1/sessions", headers=a).status_code == 201
        assert client.post("/v1/sessions", headers=a).status_code == 201
        blocked = client.post("/v1/sessions", headers=a)
        other = client.post("/v1/sessions", headers=b)

    assert blocked.status_code == 429
    assert float(blocked.headers["Retry-After"]) > 0
    assert other.status_code == 201
