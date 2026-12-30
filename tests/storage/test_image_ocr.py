"""Lazy OCR of a stored image: child evidence, cached, budgeted, and no-text marker."""

from collections.abc import Iterator
from decimal import Decimal
from uuid import uuid4

import pytest
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from substantiate.domain.budget import Budget, BudgetExceeded, Limits
from substantiate.domain.enums import Modality, SourceType
from substantiate.domain.evidence import Evidence, Location, Source, content_hash
from substantiate.ingestion.describe import NO_TEXT, OCR_PROMPT_VERSION, read_image_text
from substantiate.llm.client import StructuredClient
from substantiate.llm.fake import ScriptedCompleter
from substantiate.llm.types import MalformedOutputError, Tier
from substantiate.storage.orm import EvidenceRow
from substantiate.storage.repositories import EvidenceRepository, SourceRepository

IMAGE = b"\xff\xd8\xff" + b"jpeg-bytes"  # JPEG magic; the bytes are not decoded here
MODELS = {Tier.VISION: ["fake/vision"]}


@pytest.fixture
def session(migrated_engine: Engine) -> Iterator[Session]:
    with Session(migrated_engine) as db:
        yield db
        db.rollback()


def _budget(max_tokens: int = 100_000) -> Budget:
    return Budget(
        limits=Limits(
            max_tokens=max_tokens,
            max_cost_usd=Decimal("1"),
            max_calls=10,
            max_seconds=600,
        )
    )


def _image(session: Session) -> Evidence:
    source = Source(
        id=uuid4(),
        source_type=SourceType.OTHER,
        origin=f"upload:{uuid4()}",
    )
    stored_source, _ = SourceRepository(session).get_or_add(source)
    text = f"Uploaded image, {len(IMAGE)} bytes"
    image = Evidence(
        id=uuid4(),
        source_id=stored_source.id,
        content=text,
        modality=Modality.FIGURE,
        location=Location(),
        extraction_method="image-parser",
        content_hash=content_hash(text),
    )
    stored, _ = EvidenceRepository(session).get_or_add(image)
    session.flush()
    return stored


def _client(*replies: str | Exception) -> tuple[StructuredClient, ScriptedCompleter]:
    completer = ScriptedCompleter(list(replies))
    return StructuredClient(completer=completer, models=MODELS), completer


def test_ocr_text_is_stored_as_text_child_of_the_image(session: Session) -> None:
    image = _image(session)
    client, completer = _client('{"text": "Invoice 1042\\nTotal 99.00"}')

    child = read_image_text(
        session, image_id=image.id, image_bytes=IMAGE, client=client, budget=_budget()
    )

    assert child.parent_element_id == image.id
    assert child.modality is Modality.TEXT
    assert child.content == "Invoice 1042\nTotal 99.00"
    assert child.extraction_method == (f"vision-ocr:fake/vision:{OCR_PROMPT_VERSION}")
    assert completer.calls[0].image_count == 1


def test_second_request_returns_stored_text_without_a_call(session: Session) -> None:
    image = _image(session)
    client, completer = _client('{"text": "Hello"}')

    first = read_image_text(
        session, image_id=image.id, image_bytes=IMAGE, client=client, budget=_budget()
    )
    second = read_image_text(
        session, image_id=image.id, image_bytes=IMAGE, client=client, budget=_budget()
    )

    assert second.id == first.id
    assert len(completer.calls) == 1


def test_an_image_with_no_text_stores_the_marker_so_it_is_not_sent_again(
    session: Session,
) -> None:
    image = _image(session)
    client, completer = _client('{"text": ""}')

    first = read_image_text(
        session, image_id=image.id, image_bytes=IMAGE, client=client, budget=_budget()
    )
    read_image_text(
        session, image_id=image.id, image_bytes=IMAGE, client=client, budget=_budget()
    )

    assert first.content == NO_TEXT
    assert len(completer.calls) == 1


def test_budget_refusal_stores_nothing(session: Session) -> None:
    image = _image(session)
    client, completer = _client('{"text": "x"}')

    with pytest.raises(BudgetExceeded):
        read_image_text(
            session,
            image_id=image.id,
            image_bytes=IMAGE,
            client=client,
            budget=_budget(max_tokens=1),
        )

    assert completer.calls == []
    assert (
        session.scalars(
            select(EvidenceRow).where(EvidenceRow.parent_element_id == image.id)
        ).first()
        is None
    )


def test_malformed_reply_raises_and_stores_nothing(session: Session) -> None:
    image = _image(session)
    client, _ = _client("not json", "still not json", "nope")

    with pytest.raises(MalformedOutputError):
        read_image_text(
            session,
            image_id=image.id,
            image_bytes=IMAGE,
            client=client,
            budget=_budget(),
        )

    assert (
        session.scalars(
            select(EvidenceRow).where(EvidenceRow.parent_element_id == image.id)
        ).first()
        is None
    )
