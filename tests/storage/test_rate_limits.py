from collections.abc import Callable
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import Engine

from substantiate.storage.rate_limits import PostgresRateLimiter

T0 = datetime(2026, 12, 31, 12, 0, tzinfo=UTC)


def _clock(start: datetime) -> tuple[Callable[[], datetime], list[datetime]]:
    now = [start]
    return (lambda: now[0]), now


def test_limit_counts_hits_from_every_process(migrated_engine: Engine) -> None:
    clock, _ = _clock(T0)
    # Two instances on one database stand in for two API processes.
    first = PostgresRateLimiter(migrated_engine, limit=2, clock=clock)
    second = PostgresRateLimiter(migrated_engine, limit=2, clock=clock)

    assert first.hit("key") is None
    assert second.hit("key") is None
    assert first.hit("key") is not None
    assert second.hit("key") is not None


def test_refused_hit_reports_seconds_until_oldest_leaves(
    migrated_engine: Engine,
) -> None:
    clock, now = _clock(T0)
    limiter = PostgresRateLimiter(migrated_engine, limit=1, clock=clock)
    assert limiter.hit("key") is None

    now[0] = T0 + timedelta(seconds=15)
    assert limiter.hit("key") == pytest.approx(45.0)


def test_window_frees_a_slot(migrated_engine: Engine) -> None:
    clock, now = _clock(T0)
    limiter = PostgresRateLimiter(migrated_engine, limit=1, clock=clock)
    assert limiter.hit("key") is None
    assert limiter.hit("key") is not None

    now[0] = T0 + timedelta(seconds=61)
    assert limiter.hit("key") is None


def test_buckets_are_counted_separately(migrated_engine: Engine) -> None:
    clock, _ = _clock(T0)
    limiter = PostgresRateLimiter(migrated_engine, limit=1, clock=clock)
    assert limiter.hit("alice") is None
    assert limiter.hit("bob") is None
    assert limiter.hit("alice") is not None


def test_rejects_invalid_limits(migrated_engine: Engine) -> None:
    with pytest.raises(ValueError):
        PostgresRateLimiter(migrated_engine, limit=0)
