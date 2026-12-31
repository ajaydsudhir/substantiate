from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy import Engine, delete, func, select
from sqlalchemy.orm import Session

from substantiate.domain.investigation import Investigation
from substantiate.storage.call_cache import CallCache
from substantiate.storage.orm import CallCacheRow, InvestigationRow
from substantiate.storage.session_repository import SessionRepository

T0 = datetime(2026, 12, 31, 12, 0, tzinfo=UTC)


def _investigation(engine: Engine):  # type: ignore[no-untyped-def]
    with Session(engine) as db:
        repo = SessionRepository(db)
        session_id = uuid4()
        repo.open_session(session_id, T0)
        investigation_id = uuid4()
        repo.add_investigation(
            Investigation(
                id=investigation_id, session_id=session_id, query="q", created_at=T0
            )
        )
        db.commit()
    return investigation_id


def test_put_then_get_returns_payload_and_first_write_wins(
    migrated_engine: Engine,
) -> None:
    investigation_id = _investigation(migrated_engine)
    cache = CallCache(migrated_engine, investigation_id)

    assert cache.get("k") is None
    cache.put("k", {"text": "first", "usage": {"cost_usd": "0.02"}})
    cache.put("k", {"text": "second", "usage": {}})

    assert cache.get("k") == {"text": "first", "usage": {"cost_usd": "0.02"}}


def test_purging_an_investigation_deletes_its_cached_calls(
    migrated_engine: Engine,
) -> None:
    investigation_id = _investigation(migrated_engine)
    CallCache(migrated_engine, investigation_id).put("k", {"text": "x", "usage": {}})

    with Session(migrated_engine) as db:
        db.execute(
            delete(InvestigationRow).where(InvestigationRow.id == investigation_id)
        )
        db.commit()
        remaining = db.scalar(select(func.count()).select_from(CallCacheRow))
    assert remaining == 0
