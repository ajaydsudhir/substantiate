from collections.abc import Iterator
from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session

from substantiate.api.app import create_app
from substantiate.domain.investigation import Investigation, InvestigationStatus
from substantiate.storage.orm import InvestigationRow, SessionRow, SourceRow
from substantiate.storage.session_repository import SessionRepository

NOW = datetime(2026, 12, 23, 12, 0, tzinfo=UTC)


@pytest.fixture
def client(migrated_engine: Engine) -> Iterator[TestClient]:
    with TestClient(create_app(engine=migrated_engine)) as test_client:
        yield test_client


def _investigation(session_id: UUID) -> Investigation:
    return Investigation(
        id=uuid4(),
        session_id=session_id,
        query="q",
        status=InvestigationStatus.ANSWERED,
        created_at=NOW,
    )


def test_create_session_returns_an_open_session(client: TestClient) -> None:
    response = client.post("/v1/sessions")

    assert response.status_code == 201
    body = response.json()
    assert UUID(body["id"])
    assert body["closed_at"] is None


def test_closing_purges_only_that_session(
    client: TestClient, migrated_engine: Engine
) -> None:
    keep, drop = uuid4(), uuid4()
    with Session(migrated_engine) as db:
        repo = SessionRepository(db)
        for sid in (keep, drop):
            db.add(SessionRow(id=sid, created_at=NOW, last_seen_at=NOW))
        db.flush()
        repo.add_investigation(_investigation(drop))
        repo.add_investigation(_investigation(keep))
        db.add(SourceRow(id=uuid4(), source_type="paper", origin="o", lineage_key="k"))
        db.commit()

    response = client.delete(f"/v1/sessions/{drop}")

    assert response.status_code == 200
    assert response.json()["purged_investigations"] == 1
    with Session(migrated_engine) as db:
        remaining = db.scalars(select(InvestigationRow.session_id)).all()
        sources = db.scalar(select(func.count()).select_from(SourceRow))
    assert remaining == [keep]
    assert sources == 1  # persistent rows survive a purge


def test_closed_session_is_marked_and_closing_again_is_harmless(
    client: TestClient,
) -> None:
    sid = client.post("/v1/sessions").json()["id"]

    first = client.delete(f"/v1/sessions/{sid}")
    second = client.delete(f"/v1/sessions/{sid}")

    assert first.status_code == 200
    assert first.json()["status"] == "closed"
    assert second.status_code == 200
    assert second.json()["purged_investigations"] == 0


def test_unknown_session_is_404(client: TestClient) -> None:
    assert client.delete(f"/v1/sessions/{uuid4()}").status_code == 404


def test_session_routes_need_a_database() -> None:
    with TestClient(create_app()) as bare:
        response = bare.post("/v1/sessions")

    assert response.status_code == 503


def test_create_session_commits_before_it_returns(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # The DB dependency commits after the response is sent, so a client can ask
    # about the new session before the row is visible. The route must commit itself.
    from types import SimpleNamespace
    from typing import cast
    from unittest.mock import MagicMock

    from fastapi import Request
    from sqlalchemy.orm import Session as OrmSession

    from substantiate.api import sessions

    db = MagicMock(spec=OrmSession)
    db.__enter__.return_value = db
    monkeypatch.setattr(sessions, "Session", lambda engine: db)
    request = SimpleNamespace(
        app=SimpleNamespace(state=SimpleNamespace(engine=object(), replay=None))
    )

    sessions.create_session(cast(Request, request), NOW)

    db.commit.assert_called_once()


def test_close_is_refused_with_409_while_a_question_runs(
    client: TestClient, migrated_engine: Engine
) -> None:
    # Regression: closing during a run purged it, and its spend left the daily total.
    sid = uuid4()
    with Session(migrated_engine) as db:
        db.add(SessionRow(id=sid, created_at=NOW, last_seen_at=NOW))
        db.flush()
        SessionRepository(db).add_investigation(
            Investigation(
                id=uuid4(),
                session_id=sid,
                query="q",
                status=InvestigationStatus.RUNNING,
                created_at=NOW,
            )
        )
        db.commit()

    response = client.delete(f"/v1/sessions/{sid}")

    assert response.status_code == 409
    with Session(migrated_engine) as db:
        assert db.scalar(select(func.count()).select_from(InvestigationRow)) == 1
        row = db.get(SessionRow, sid)
        assert row is not None
        assert row.closed_at is None
