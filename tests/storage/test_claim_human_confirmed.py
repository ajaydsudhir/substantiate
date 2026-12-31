"""A claim a person confirmed is stored and read back as confirmed (task 11.5).
Needs Postgres."""

from collections.abc import Iterator
from datetime import UTC, datetime
from uuid import uuid4

import pytest
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from substantiate.domain.claims import Claim
from substantiate.domain.investigation import Investigation
from substantiate.storage.session_repository import SessionRepository


@pytest.fixture
def session(migrated_engine: Engine) -> Iterator[Session]:
    with Session(migrated_engine) as db:
        yield db
        db.rollback()


def _claim(repo: SessionRepository, *, confirmed: bool) -> Claim:
    investigation = Investigation(
        id=uuid4(),
        session_id=uuid4(),
        query="Does tool X support JSON?",
        created_at=datetime(2026, 12, 31, 9, 0, tzinfo=UTC),
    )
    repo.add_investigation(investigation)
    claim = Claim(
        id=uuid4(),
        investigation_id=investigation.id,
        text="Tool X supports JSON output.",
        claim_type="fact",
        human_confirmed=confirmed,
    )
    repo.add_claim(claim)
    return claim


def test_a_confirmed_claim_reads_back_as_confirmed(session: Session) -> None:
    repo = SessionRepository(session)
    claim = _claim(repo, confirmed=True)

    [(stored, _)] = repo.list_claims(claim.investigation_id)

    assert stored.human_confirmed is True
    # The system's own verdict is untouched: a confirmation is not a verification.
    assert stored.verification_status.value == "pending"


def test_an_unconfirmed_claim_reads_back_as_unconfirmed(session: Session) -> None:
    repo = SessionRepository(session)
    claim = _claim(repo, confirmed=False)

    [(stored, _)] = repo.list_claims(claim.investigation_id)

    assert stored.human_confirmed is False
