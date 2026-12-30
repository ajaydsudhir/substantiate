"""Session expiry: close and purge sessions idle for longer than the TTL.

Run it on a timer, for example every hour:

    uv run python -m substantiate.api.expiry --ttl-hours 24

Each closed session is purged the same way a client's close is: its investigations,
claims, verdicts and trace go; persistent evidence stays.
"""

import argparse
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from uuid import UUID

import structlog
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from substantiate.api.uploads import release_session_uploads
from substantiate.settings import Settings
from substantiate.storage.engine import make_engine
from substantiate.storage.session_repository import SessionRepository

log = structlog.get_logger()


def expire_sessions(
    engine: Engine,
    *,
    ttl: timedelta,
    now: datetime,
    on_closed: Callable[[UUID], object] | None = None,
) -> int:
    """Close every open session last seen before `now - ttl`. Returns the count.

    A session with a question still running, or one renewed since the list was read,
    is left open. Each session is checked and closed in its own transaction, under
    its row lock (see SessionRepository.expire). `on_closed` runs after each close;
    the CLI uses it to delete the session's upload blobs.
    """
    if ttl <= timedelta(0):
        raise ValueError("ttl must be positive")
    cutoff = now - ttl
    with Session(engine) as db:
        candidates = SessionRepository(db).stale_session_ids(cutoff)
    closed = 0
    for session_id in candidates:
        with Session(engine) as db:
            if SessionRepository(db).expire(session_id, cutoff, now):
                closed += 1
                if on_closed is not None:
                    on_closed(session_id)
            else:
                log.info("session not expired", session_id=str(session_id))
            db.commit()
    return closed


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Close and purge idle sessions.")
    parser.add_argument("--ttl-hours", type=float, required=True)
    args = parser.parse_args(argv)
    settings = Settings()
    engine = make_engine(settings.database_url)
    upload_root = settings.upload_dir
    closed = expire_sessions(
        engine,
        ttl=timedelta(hours=args.ttl_hours),
        now=datetime.now(UTC),
        on_closed=lambda session_id: release_session_uploads(
            engine, upload_root, session_id
        ),
    )
    log.info("sessions expired", closed=closed)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
