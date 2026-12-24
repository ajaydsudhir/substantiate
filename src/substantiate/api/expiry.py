"""Session expiry: close and purge sessions idle for longer than the TTL.

Run it on a timer, for example every hour:

    uv run python -m substantiate.api.expiry --ttl-hours 24

Each closed session is purged the same way a client's close is: its investigations,
claims, verdicts and trace go; persistent evidence stays.
"""

import argparse
from datetime import UTC, datetime, timedelta

import structlog
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from substantiate.settings import Settings
from substantiate.storage.engine import make_engine
from substantiate.storage.session_repository import SessionBusy, SessionRepository

log = structlog.get_logger()


def expire_sessions(engine: Engine, *, ttl: timedelta, now: datetime) -> int:
    """Close every open session last seen before `now - ttl`. Returns the count.

    A session with a question still running is left open for the next run.
    """
    if ttl <= timedelta(0):
        raise ValueError("ttl must be positive")
    closed = 0
    with Session(engine) as db:
        repo = SessionRepository(db)
        for session_id in repo.stale_session_ids(now - ttl):
            try:
                repo.close(session_id, now)
            except SessionBusy:
                log.info("session busy, not expired", session_id=str(session_id))
                continue
            closed += 1
        db.commit()
    return closed


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Close and purge idle sessions.")
    parser.add_argument("--ttl-hours", type=float, required=True)
    args = parser.parse_args(argv)
    engine = make_engine(Settings().database_url)
    closed = expire_sessions(
        engine,
        ttl=timedelta(hours=args.ttl_hours),
        now=datetime.now(UTC),
    )
    log.info("sessions expired", closed=closed)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
