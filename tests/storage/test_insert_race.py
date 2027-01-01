"""A passage or source stored by a parallel worker between lookup and insert is reused,
not an error. Regression for the scholarly IntegrityError seen in a live run."""

from typing import Any, cast
from uuid import uuid4

import pytest
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from substantiate.domain.enums import Modality, SourceType
from substantiate.domain.evidence import Evidence, Location, Source, content_hash
from substantiate.storage.repositories import EvidenceRepository, SourceRepository


def _miss_first_lookup(db: Session, monkeypatch: pytest.MonkeyPatch) -> None:
    """The first lookup of this session misses, as if it ran before another commit."""
    real_scalar = cast(Any, db.scalar)
    calls = {"n": 0}

    def scalar(*args: Any, **kwargs: Any) -> Any:
        calls["n"] += 1
        return None if calls["n"] == 1 else real_scalar(*args, **kwargs)

    monkeypatch.setattr(db, "scalar", scalar)


def test_evidence_stored_by_another_transaction_is_reused(
    migrated_engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = Source(
        id=uuid4(), source_type=SourceType.PEER_REVIEWED_PAPER, origin="doi:10.1/race"
    )
    text = "Race passage."
    first = Evidence(
        id=uuid4(),
        source_id=source.id,
        content=text,
        modality=Modality.TEXT,
        location=Location(page=1),
        extraction_method="test",
        content_hash=content_hash(text),
    )
    with Session(migrated_engine) as other:
        SourceRepository(other).get_or_add(source)
        stored, _ = EvidenceRepository(other).get_or_add(first)
        other.commit()

    second = first.model_copy(update={"id": uuid4()})
    with Session(migrated_engine) as db:
        repo = EvidenceRepository(db)
        real_find = repo.find_id
        misses = iter([None])
        monkeypatch.setattr(
            repo,
            "find_id",
            lambda *a, **k: next(misses, None) or real_find(*a, **k),
        )
        got, added = repo.get_or_add(second)
        db.commit()

    assert added is False
    assert got.id == stored.id


def test_source_stored_by_another_transaction_is_reused(
    migrated_engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = Source(
        id=uuid4(), source_type=SourceType.PEER_REVIEWED_PAPER, origin="doi:10.1/race2"
    )
    with Session(migrated_engine) as other:
        stored, _ = SourceRepository(other).get_or_add(source)
        other.commit()

    again = source.model_copy(update={"id": uuid4()})
    with Session(migrated_engine) as db:
        _miss_first_lookup(db, monkeypatch)
        got, added = SourceRepository(db).get_or_add(again)
        db.commit()

    assert added is False
    assert got.id == stored.id
