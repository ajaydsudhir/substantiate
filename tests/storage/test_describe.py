from collections.abc import Iterator
from decimal import Decimal
from uuid import uuid4

import pytest
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from substantiate.domain.budget import Budget, BudgetExceeded, Limits
from substantiate.domain.enums import Modality, SourceType
from substantiate.domain.evidence import Evidence, Location, Source, content_hash
from substantiate.ingestion.describe import PROMPT_VERSION, describe_figure
from substantiate.llm.client import StructuredClient
from substantiate.llm.fake import ScriptedCompleter
from substantiate.llm.types import MalformedOutputError, Tier
from substantiate.storage.orm import EvidenceRow
from substantiate.storage.repositories import EvidenceRepository, SourceRepository

PNG = b"\x89PNG\r\n\x1a\n" + b"figure-bytes"
GOOD = '{"kind": "chart", "description": "Bars show throughput rising to 40."}'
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


def _figure(session: Session, text: str = "Figure 3: throughput by model.") -> Evidence:
    source = Source(
        id=uuid4(),
        source_type=SourceType.OFFICIAL_REPORT,
        origin=f"https://example.org/{uuid4()}",
    )
    stored_source, _ = SourceRepository(session).get_or_add(source)
    figure = Evidence(
        id=uuid4(),
        source_id=stored_source.id,
        content=text,
        modality=Modality.FIGURE,
        location=Location(page=3, section="Results"),
        extraction_method="docling",
        content_hash=content_hash(text),
    )
    stored, _ = EvidenceRepository(session).get_or_add(figure)
    session.flush()
    return stored


def test_description_is_stored_as_child_of_the_figure(session: Session) -> None:
    figure = _figure(session)
    completer = ScriptedCompleter([GOOD])

    description = describe_figure(
        session,
        figure_id=figure.id,
        image_png=PNG,
        client=StructuredClient(completer=completer, models=MODELS),
        budget=_budget(),
    )

    assert description.parent_element_id == figure.id
    assert description.modality is Modality.CHART
    assert description.location == figure.location
    assert description.extraction_method == (f"vision:fake/vision:{PROMPT_VERSION}")
    assert completer.calls[0].image_count == 1


def test_second_request_returns_the_stored_description_without_a_call(
    session: Session,
) -> None:
    figure = _figure(session)
    completer = ScriptedCompleter([GOOD])
    client = StructuredClient(completer=completer, models=MODELS)

    first = describe_figure(
        session, figure_id=figure.id, image_png=PNG, client=client, budget=_budget()
    )
    second = describe_figure(
        session, figure_id=figure.id, image_png=PNG, client=client, budget=_budget()
    )

    assert second.id == first.id
    assert len(completer.calls) == 1
    rows = session.scalars(
        select(EvidenceRow).where(EvidenceRow.parent_element_id == figure.id)
    ).all()
    assert len(rows) == 1


def test_budget_refusal_stores_nothing(session: Session) -> None:
    figure = _figure(session)
    completer = ScriptedCompleter([GOOD])

    with pytest.raises(BudgetExceeded):
        describe_figure(
            session,
            figure_id=figure.id,
            image_png=PNG,
            client=StructuredClient(completer=completer, models=MODELS),
            budget=_budget(max_tokens=1),
        )

    assert completer.calls == []
    assert (
        session.scalars(
            select(EvidenceRow).where(EvidenceRow.parent_element_id == figure.id)
        ).first()
        is None
    )


def test_malformed_reply_raises_and_stores_nothing(session: Session) -> None:
    figure = _figure(session)
    completer = ScriptedCompleter(["not json", "still not json", "nope"])

    with pytest.raises(MalformedOutputError):
        describe_figure(
            session,
            figure_id=figure.id,
            image_png=PNG,
            client=StructuredClient(completer=completer, models=MODELS),
            budget=_budget(),
        )

    assert (
        session.scalars(
            select(EvidenceRow).where(EvidenceRow.parent_element_id == figure.id)
        ).first()
        is None
    )


def test_unknown_figure_id_is_refused(session: Session) -> None:
    with pytest.raises(LookupError):
        describe_figure(
            session,
            figure_id=uuid4(),
            image_png=PNG,
            client=StructuredClient(completer=ScriptedCompleter([GOOD]), models=MODELS),
            budget=_budget(),
        )


def test_identical_descriptions_of_two_figures_are_each_stored(
    session: Session,
) -> None:
    first = _figure(session, "Figure 3: throughput by model.")
    second = _figure(session, "Figure 4: latency by model.")
    completer = ScriptedCompleter([GOOD, GOOD])
    client = StructuredClient(completer=completer, models=MODELS)

    one = describe_figure(
        session, figure_id=first.id, image_png=PNG, client=client, budget=_budget()
    )
    two = describe_figure(
        session, figure_id=second.id, image_png=PNG, client=client, budget=_budget()
    )

    assert one.id != two.id
    assert one.parent_element_id == first.id
    assert two.parent_element_id == second.id
    assert len(completer.calls) == 2  # the second figure was not served from the first
    again = describe_figure(
        session, figure_id=second.id, image_png=PNG, client=client, budget=_budget()
    )
    assert again.id == two.id
    assert len(completer.calls) == 2
