from datetime import UTC, datetime, timedelta
from threading import Thread
from uuid import UUID, uuid4

from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session

from substantiate.api.expiry import expire_sessions
from substantiate.domain.investigation import Investigation, InvestigationStatus
from substantiate.storage.orm import InvestigationRow, SessionRow
from substantiate.storage.session_repository import SessionRepository

NOW = datetime(2026, 12, 23, 12, 0, tzinfo=UTC)
TTL = timedelta(hours=1)


def _investigation(
    session_id: UUID, status: InvestigationStatus = InvestigationStatus.ANSWERED
) -> Investigation:
    return Investigation(
        id=uuid4(),
        session_id=session_id,
        query="q",
        status=status,
        created_at=NOW,
    )


def test_idle_sessions_are_closed_and_purged_and_active_ones_are_kept(
    migrated_engine: Engine,
) -> None:
    idle, active = uuid4(), uuid4()
    with Session(migrated_engine) as db:
        repo = SessionRepository(db)
        repo.open_session(idle, NOW - timedelta(hours=2))
        repo.open_session(active, NOW - timedelta(minutes=5))
        repo.add_investigation(_investigation(idle))
        repo.add_investigation(_investigation(active))
        db.commit()

    closed = expire_sessions(migrated_engine, ttl=TTL, now=NOW)

    assert closed == 1
    with Session(migrated_engine) as db:
        repo = SessionRepository(db)
        expired = repo.get_session(idle)
        kept = repo.get_session(active)
        assert expired is not None and expired.closed_at == NOW
        assert kept is not None and kept.is_open
        idle_rows = db.scalar(
            select(func.count())
            .select_from(InvestigationRow)
            .where(InvestigationRow.session_id == idle)
        )
        active_rows = db.scalar(
            select(func.count())
            .select_from(InvestigationRow)
            .where(InvestigationRow.session_id == active)
        )
        assert idle_rows == 0
        assert active_rows == 1


def test_a_second_pass_finds_nothing_new(migrated_engine: Engine) -> None:
    sid = uuid4()
    with Session(migrated_engine) as db:
        SessionRepository(db).open_session(sid, NOW - timedelta(days=1))
        db.commit()

    assert expire_sessions(migrated_engine, ttl=TTL, now=NOW) == 1
    assert expire_sessions(migrated_engine, ttl=TTL, now=NOW) == 0


def test_a_busy_session_is_left_open_for_the_next_run(migrated_engine: Engine) -> None:
    busy = uuid4()
    with Session(migrated_engine) as db:
        SessionRepository(db).open_session(busy, NOW - timedelta(hours=2))
        db.commit()
    with Session(migrated_engine) as db:
        SessionRepository(db).add_investigation(
            _investigation(busy, InvestigationStatus.RUNNING)
        )
        db.commit()

    closed = expire_sessions(migrated_engine, ttl=TTL, now=NOW)

    assert closed == 0
    with Session(migrated_engine) as db:
        row = db.get(SessionRow, busy)
        assert row is not None
        assert row.closed_at is None


def test_a_question_started_after_the_idle_check_keeps_the_session_open(
    migrated_engine: Engine,
) -> None:
    sid = uuid4()
    cutoff = NOW - TTL
    with Session(migrated_engine) as db:
        SessionRepository(db).open_session(sid, NOW - timedelta(hours=2))
        db.commit()
    # The session was idle when expiry listed it. A question then renews its clock.
    with Session(migrated_engine) as db:
        SessionRepository(db).touch(sid, NOW)
        db.commit()

    with Session(migrated_engine) as db:
        expired = SessionRepository(db).expire(sid, cutoff, NOW)
        db.commit()

    assert expired is False
    with Session(migrated_engine) as db:
        row = db.get(SessionRow, sid)
        assert row is not None and row.closed_at is None


def test_expiry_waits_for_a_question_that_holds_the_session_row(
    migrated_engine: Engine,
) -> None:
    sid = uuid4()
    cutoff = NOW - TTL
    with Session(migrated_engine) as db:
        SessionRepository(db).open_session(sid, NOW - timedelta(hours=2))
        db.commit()

    # The ask takes the session row lock and adds its running investigation, but
    # does not commit yet. Expiry runs in another thread and must wait for it.
    ask = Session(migrated_engine)
    repo = SessionRepository(ask)
    assert repo.get_session(sid, for_update=True) is not None
    repo.touch(sid, NOW)
    repo.add_investigation(_investigation(sid, InvestigationStatus.RUNNING))

    result: dict[str, bool] = {}

    def expire_in_thread() -> None:
        with Session(migrated_engine) as db:
            result["expired"] = SessionRepository(db).expire(sid, cutoff, NOW)
            db.commit()

    worker = Thread(target=expire_in_thread)
    worker.start()
    ask.commit()
    ask.close()
    worker.join(timeout=30)

    assert not worker.is_alive()
    assert result == {"expired": False}
    with Session(migrated_engine) as db:
        row = db.get(SessionRow, sid)
        assert row is not None and row.closed_at is None
