"""Question to answer to evidence trace, through the API, with fixtures.

The LLM is scripted and the workers return stored evidence, so nothing here calls a
model or a search provider. Storage, the graph, the runner and every read route are
the real code.
"""

from collections.abc import Iterator
from types import SimpleNamespace
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine

from substantiate.api.app import create_app
from substantiate.api.investigations import SESSION_HEADER

QUERY = "does tool X support JSON output"
PAPER = "Tool X returns JSON when asked."
MANUAL = "The Tool X manual lists a JSON output option."


@pytest.fixture
def client(
    migrated_engine: Engine,
    stored: tuple[UUID, UUID],
    stored_pipeline: SimpleNamespace,
) -> Iterator[TestClient]:
    runner = stored_pipeline.runner(migrated_engine, stored)
    app = create_app(migrated_engine, runner=runner)
    with TestClient(app) as test_client:
        yield test_client


def test_question_to_answer_to_evidence_trace(
    client: TestClient, stored: tuple[UUID, UUID]
) -> None:
    session_id = client.post("/v1/sessions").json()["id"]
    asked = client.post(f"/v1/sessions/{session_id}/ask", json={"query": QUERY})
    assert asked.status_code == 202
    investigation_id = asked.json()["investigation_id"]

    headers = {SESSION_HEADER: session_id}
    with client.stream(
        "GET", f"/v1/investigations/{investigation_id}/events", headers=headers
    ) as r:
        stream = r.read().decode()
    assert "event: done" in stream

    answer = client.get(
        f"/v1/investigations/{investigation_id}", headers=headers
    ).json()
    assert answer["status"] == "answered"
    assert answer["answer_status"] == "strong"
    assert answer["answer"].startswith("Verified:")
    assert "Tool X supports JSON output." in answer["answer"]

    trace = client.get(
        f"/v1/investigations/{investigation_id}/trace", headers=headers
    ).json()
    stages = [event["stage"] for event in trace]
    assert stages[0] == "interpret" and stages[-1] == "answer"

    claims = client.get(
        f"/v1/investigations/{investigation_id}/claims", headers=headers
    ).json()
    cited = {
        verdict["evidence_id"] for claim in claims for verdict in claim["relationships"]
    }
    assert {str(stored[0]), str(stored[1])} <= cited
    for evidence_id in cited:
        evidence = client.get(f"/v1/evidence/{evidence_id}").json()
        assert evidence["location"]["page"] in (3, 7)
        assert evidence["source"]["published_on"] == "2025-03-01"
        assert evidence["source"]["credibility_tier"]

    markdown = client.get(
        f"/v1/investigations/{investigation_id}/export?format=markdown",
        headers=headers,
    )
    assert "[1]" in markdown.text and "[2]" in markdown.text


def test_closing_the_session_purges_the_run_but_keeps_evidence(
    client: TestClient, stored: tuple[UUID, UUID]
) -> None:
    session_id = client.post("/v1/sessions").json()["id"]
    investigation_id = client.post(
        f"/v1/sessions/{session_id}/ask", json={"query": QUERY}
    ).json()["investigation_id"]
    headers = {SESSION_HEADER: session_id}
    client.get(
        f"/v1/investigations/{investigation_id}", headers=headers
    )  # let it start
    with client.stream(
        "GET", f"/v1/investigations/{investigation_id}/events", headers=headers
    ) as r:
        r.read()

    closed = client.delete(f"/v1/sessions/{session_id}")

    assert closed.json()["purged_investigations"] == 1
    assert (
        client.get(
            f"/v1/investigations/{investigation_id}", headers=headers
        ).status_code
        == 404
    )
    assert client.get(f"/v1/evidence/{stored[0]}").status_code == 200
