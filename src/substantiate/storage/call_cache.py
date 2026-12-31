"""Per-investigation cache of completed paid calls (ADR 0024, 7.4).

Stores plain JSON payloads keyed by a request hash. The LLM layer decides what a
payload means, so this module does not import the LLM package.
"""

from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import Engine, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from substantiate.storage.orm import CallCacheRow


class CallCache:
    """Cache for one investigation. Writes are idempotent: the first reply for a key
    is kept, so a retried write cannot change what a re-run reads."""

    def __init__(self, engine: Engine, investigation_id: UUID) -> None:
        self._engine = engine
        self._investigation_id = investigation_id

    def get(self, key: str) -> dict[str, Any] | None:
        with Session(self._engine) as db:
            row = db.scalar(
                select(CallCacheRow.payload).where(
                    CallCacheRow.investigation_id == self._investigation_id,
                    CallCacheRow.key == key,
                )
            )
        return row

    def put(self, key: str, payload: dict[str, Any]) -> None:
        with Session(self._engine) as db:
            db.execute(
                insert(CallCacheRow)
                .values(
                    investigation_id=self._investigation_id,
                    key=key,
                    payload=payload,
                    created_at=datetime.now(UTC),
                )
                .on_conflict_do_nothing()
            )
            db.commit()
