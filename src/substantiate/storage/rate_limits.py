"""Sliding-window rate limit kept in Postgres, so every API process shares one count.

Same `hit` contract as `api.security.RateLimiter`: None if the request is allowed,
else seconds until the next one is. A transaction-scoped advisory lock per bucket
serialises the count and the insert, so two processes cannot both pass the last slot.
"""

import hashlib
import math
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from sqlalchemy import Engine, delete, func, select
from sqlalchemy.orm import Session

from substantiate.storage.orm import RateHitRow


def _lock_key(bucket: str) -> int:
    """A signed 64-bit key for pg_advisory_xact_lock, derived from the bucket."""
    digest = hashlib.sha256(bucket.encode()).digest()
    return int.from_bytes(digest[:8], "big", signed=True)


class PostgresRateLimiter:
    def __init__(
        self,
        engine: Engine,
        *,
        limit: int,
        window_seconds: float = 60.0,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        if limit < 1 or window_seconds <= 0:
            raise ValueError("limit must be at least 1 and the window positive")
        self._engine = engine
        self._limit = limit
        self._window = timedelta(seconds=window_seconds)
        self._clock = clock

    def hit(self, bucket: str) -> float | None:
        """Record one request. None if allowed, else seconds until the next is."""
        now = self._clock()
        with Session(self._engine) as db:
            db.execute(select(func.pg_advisory_xact_lock(_lock_key(bucket))))
            db.execute(
                delete(RateHitRow).where(
                    RateHitRow.bucket == bucket, RateHitRow.at <= now - self._window
                )
            )
            oldest, count = db.execute(
                select(func.min(RateHitRow.at), func.count()).where(
                    RateHitRow.bucket == bucket
                )
            ).one()
            if count >= self._limit:
                db.commit()  # keeps the pruning; the refused request is not counted
                wait = (oldest + self._window - now).total_seconds()
                return math.ceil(wait * 1000) / 1000
            db.add(RateHitRow(id=uuid4(), bucket=bucket, at=now))
            db.commit()
            return None
