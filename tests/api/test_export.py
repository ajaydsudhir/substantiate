from collections.abc import Iterator
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from substantiate.api.app import create_app


def _owner(seeded: dict[str, UUID]) -> dict[str, str]:
    """The header the investigation routes need: the session that owns the run."""
    return {"X-Session-ID": str(seeded["session"])}


def _stranger() -> dict[str, str]:
    return {"X-Session-ID": str(uuid4())}


@pytest.fixture
def client(migrated_engine: Engine) -> Iterator[TestClient]:
    with TestClient(create_app(engine=migrated_engine)) as test_client:
        yield test_client


def test_json_export_holds_the_whole_record(
    client: TestClient, seeded: dict[str, UUID]
) -> None:

    response = client.get(
        f"/v1/investigations/{seeded['investigation']}/export?format=json",
        headers=_owner(seeded),
    )

    assert response.status_code == 200
    body = response.json()
    assert body["investigation"]["query"] == "does tool X support JSON?"
    assert body["claims"][0]["relationships"][0]["relationship_type"] == "supports"
    assert [event["stage"] for event in body["trace"]] == ["plan", "answer"]
    assert body["skipped_sources"] == []
    [evidence] = body["evidence"]
    assert evidence["id"] == str(seeded["evidence"])
    assert evidence["source"]["origin"] == "doi:10.1000/tool-x"


def test_markdown_export_numbers_its_citations(
    client: TestClient, seeded: dict[str, UUID]
) -> None:

    response = client.get(
        f"/v1/investigations/{seeded['investigation']}/export?format=markdown",
        headers=_owner(seeded),
    )

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/markdown")
    text = response.text
    assert text.startswith("# does tool X support JSON?")
    assert "## Claims" in text
    assert "Tool X supports JSON output." in text
    assert "[1]" in text
    assert "doi:10.1000/tool-x" in text
    assert "2025-03-01" in text
    assert "Tool X returns JSON when asked." in text


def test_unknown_format_is_rejected(
    client: TestClient, seeded: dict[str, UUID]
) -> None:

    response = client.get(
        f"/v1/investigations/{seeded['investigation']}/export?format=pdf",
        headers=_owner(seeded),
    )

    assert response.status_code == 422


def test_unknown_investigation_is_404(client: TestClient) -> None:

    assert (
        client.get(
            f"/v1/investigations/{uuid4()}/export", headers=_stranger()
        ).status_code
        == 404
    )


def test_markdown_export_lists_skipped_sources(
    client: TestClient, seeded: dict[str, UUID], migrated_engine: Engine
) -> None:
    """A source the run did not search (no key) appears in both formats (ADR 0029)."""
    from decimal import Decimal

    from substantiate.domain.investigation import Stage, TraceEvent
    from substantiate.storage.session_repository import SessionRepository

    skipped = TraceEvent(
        id=uuid4(),
        investigation_id=seeded["investigation"],
        sequence=2,
        stage=Stage.RETRIEVE,
        decision={
            "outcome": "not searched",
            "source": "github",
            "reason": "no key",
            "variable": "GITHUB_TOKEN",
        },
        cost_usd=Decimal("0"),
    )
    with Session(migrated_engine) as db:
        SessionRepository(db).add_trace_event(skipped)
        db.commit()

    markdown = client.get(
        f"/v1/investigations/{seeded['investigation']}/export?format=markdown",
        headers=_owner(seeded),
    ).text
    body = client.get(
        f"/v1/investigations/{seeded['investigation']}/export?format=json",
        headers=_owner(seeded),
    ).json()

    assert "## Skipped sources" in markdown
    assert "- github: not searched (no key; set GITHUB_TOKEN)" in markdown
    assert body["skipped_sources"] == [
        {"source": "github", "reason": "no key", "variable": "GITHUB_TOKEN"}
    ]
