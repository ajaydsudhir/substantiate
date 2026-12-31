"""Steps 253-254 over HTTP: a run pauses for a person, decides, and resumes.

The LLM is scripted and the workers return stored evidence (see conftest), so nothing
here calls a model or a search provider. Storage, the graph, the service and the
routes are the real code.
"""

from collections.abc import Callable, Generator, Iterator, Mapping
from contextlib import contextmanager
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine

from substantiate.api.app import create_app
from substantiate.api.investigations import SESSION_HEADER
from substantiate.llm.keys import MissingKeyError

QUERY = "does tool X support JSON output"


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


def _session(client: TestClient) -> str:
    session_id: str = client.post("/v1/sessions").json()["id"]
    return session_id


def _ask(client: TestClient, session_id: str, **options: bool) -> str:
    asked = client.post(
        f"/v1/sessions/{session_id}/ask", json={"query": QUERY, **options}
    )
    assert asked.status_code == 202
    investigation_id: str = asked.json()["investigation_id"]
    return investigation_id


def _wait(client: TestClient, investigation_id: str, session_id: str) -> None:
    """Follow the progress stream until the run ends or pauses (it sends `done`)."""
    with client.stream(
        "GET",
        f"/v1/investigations/{investigation_id}/events",
        headers={SESSION_HEADER: session_id},
    ) as response:
        assert "event: done" in response.read().decode()


def _read(client: TestClient, investigation_id: str, session_id: str) -> dict:
    response = client.get(
        f"/v1/investigations/{investigation_id}",
        headers={SESSION_HEADER: session_id},
    )
    assert response.status_code == 200
    body: dict = response.json()
    return body


def _paused_before_answer(client: TestClient) -> tuple[str, str]:
    session_id = _session(client)
    investigation_id = _ask(client, session_id, review=True, review_before_answer=True)
    _wait(client, investigation_id, session_id)
    return session_id, investigation_id


def test_a_run_pauses_for_review_and_a_confirmation_resumes_it(
    client: TestClient,
) -> None:
    session_id, investigation_id = _paused_before_answer(client)
    headers = {SESSION_HEADER: session_id}

    assert _read(client, investigation_id, session_id)["status"] == "awaiting_review"
    review = client.get(
        f"/v1/investigations/{investigation_id}/review", headers=headers
    )
    assert review.status_code == 200
    assert review.json()["reason"] == "before_answer"
    claim_id = review.json()["claims"][0]["id"]

    decided = client.post(
        f"/v1/investigations/{investigation_id}/decisions",
        headers=headers,
        json={"actions": [{"type": "confirm", "claim_id": claim_id}]},
    )
    assert decided.status_code == 202
    _wait(client, investigation_id, session_id)

    answer = _read(client, investigation_id, session_id)
    assert answer["status"] == "answered"
    assert "Reviewer confirmed:" in answer["answer"]
    assert (
        client.get(
            f"/v1/investigations/{investigation_id}/review", headers=headers
        ).status_code
        == 404
    )


def test_a_run_without_review_never_pauses(client: TestClient) -> None:
    session_id = _session(client)
    investigation_id = _ask(client, session_id)
    _wait(client, investigation_id, session_id)

    assert _read(client, investigation_id, session_id)["status"] == "answered"


def test_a_decision_from_another_session_is_refused(client: TestClient) -> None:
    session_id, investigation_id = _paused_before_answer(client)
    other = _session(client)

    response = client.post(
        f"/v1/investigations/{investigation_id}/decisions",
        headers={SESSION_HEADER: other},
        json={"actions": [{"type": "confirm", "claim_id": str(uuid4())}]},
    )

    assert response.status_code == 404


def test_closing_a_paused_session_abandons_the_run_and_refuses_decisions(
    client: TestClient,
) -> None:
    session_id, investigation_id = _paused_before_answer(client)

    closed = client.delete(f"/v1/sessions/{session_id}")
    assert closed.status_code == 200, "a paused run does not block close"

    response = client.post(
        f"/v1/investigations/{investigation_id}/decisions",
        headers={SESSION_HEADER: session_id},
        json={"actions": [{"type": "confirm", "claim_id": str(uuid4())}]},
    )
    assert response.status_code == 404


def test_evidence_outside_the_pending_review_is_refused(client: TestClient) -> None:
    session_id, investigation_id = _paused_before_answer(client)
    headers = {SESSION_HEADER: session_id}
    claim_id = client.get(
        f"/v1/investigations/{investigation_id}/review", headers=headers
    ).json()["claims"][0]["id"]

    response = client.post(
        f"/v1/investigations/{investigation_id}/decisions",
        headers=headers,
        json={
            "actions": [
                {"type": "drop", "claim_id": claim_id, "evidence_id": str(uuid4())}
            ]
        },
    )

    assert response.status_code == 422
    assert "under review" in response.json()["detail"]
    # A refused decision changes nothing: the run still waits.
    assert _read(client, investigation_id, session_id)["status"] == "awaiting_review"


def test_more_searches_than_the_limit_are_refused(client: TestClient) -> None:
    session_id, investigation_id = _paused_before_answer(client)
    headers = {SESSION_HEADER: session_id}
    claim_id = client.get(
        f"/v1/investigations/{investigation_id}/review", headers=headers
    ).json()["claims"][0]["id"]
    search = {"type": "search", "claim_id": claim_id}

    response = client.post(
        f"/v1/investigations/{investigation_id}/decisions",
        headers=headers,
        json={"actions": [search, search, search]},
    )

    assert response.status_code == 422
    assert "search limit" in response.json()["detail"]


def test_a_decision_on_a_run_that_is_not_waiting_is_a_conflict(
    client: TestClient,
) -> None:
    session_id = _session(client)
    investigation_id = _ask(client, session_id)
    _wait(client, investigation_id, session_id)

    response = client.post(
        f"/v1/investigations/{investigation_id}/decisions",
        headers={SESSION_HEADER: session_id},
        json={"actions": [{"type": "confirm", "claim_id": str(uuid4())}]},
    )

    assert response.status_code == 409


def test_review_before_answer_needs_review(client: TestClient) -> None:
    session_id = _session(client)

    response = client.post(
        f"/v1/sessions/{session_id}/ask",
        json={"query": QUERY, "review_before_answer": True},
    )

    assert response.status_code == 422


def _pending_claim(client: TestClient, investigation_id: str, session_id: str) -> str:
    review = client.get(
        f"/v1/investigations/{investigation_id}/review",
        headers={SESSION_HEADER: session_id},
    )
    assert review.status_code == 200
    claim_id: str = review.json()["claims"][0]["id"]
    return claim_id


@contextmanager
def _client_with_key_check(
    engine: Engine,
    stored: tuple[UUID, UUID],
    stored_pipeline: SimpleNamespace,
    key_check: Callable[[Mapping[str, str]], None],
) -> Generator[TestClient]:
    runner = stored_pipeline.runner(engine, stored)
    with TestClient(create_app(engine, runner=runner, key_check=key_check)) as client:
        yield client


def _pending_claim(client: TestClient, investigation_id: str, session_id: str) -> str:
    review = client.get(
        f"/v1/investigations/{investigation_id}/review",
        headers={SESSION_HEADER: session_id},
    )
    assert review.status_code == 200
    claim_id: str = review.json()["claims"][0]["id"]
    return claim_id


def test_a_resume_without_a_base_key_is_refused_and_changes_nothing(
    migrated_engine: Engine,
    stored: tuple[UUID, UUID],
    stored_pipeline: SimpleNamespace,
) -> None:
    """Resume asks only for missing keys (task 11.4). A refused decision applies
    nothing: the run stays waiting, so the person can resume once the key is given."""

    armed = [False]  # the check also guards `ask`; refuse only once the run is paused

    def refuse(supplied: Mapping[str, str]) -> None:
        if armed[0]:
            raise MissingKeyError(["ANTHROPIC_API_KEY"])

    with _client_with_key_check(migrated_engine, stored, stored_pipeline, refuse) as c:
        session_id, investigation_id = _paused_before_answer(c)
        claim_id = _pending_claim(c, investigation_id, session_id)
        armed[0] = True
        response = c.post(
            f"/v1/investigations/{investigation_id}/decisions",
            headers={SESSION_HEADER: session_id},
            json={"actions": [{"type": "confirm", "claim_id": claim_id}]},
        )

        assert response.status_code == 422
        detail = response.json()["detail"]
        assert detail["missing"] == ["ANTHROPIC_API_KEY"]
        assert "ANTHROPIC_API_KEY" in detail["message"]
        status = _read(c, investigation_id, session_id)["status"]
        assert status == "awaiting_review"


def test_a_resume_with_the_missing_key_proceeds_and_the_key_is_not_stored(
    migrated_engine: Engine,
    stored: tuple[UUID, UUID],
    stored_pipeline: SimpleNamespace,
) -> None:
    seen: list[Mapping[str, str]] = []
    secret = "sk-test-not-stored-123"

    def accept(supplied: Mapping[str, str]) -> None:
        seen.append(supplied)

    with _client_with_key_check(migrated_engine, stored, stored_pipeline, accept) as c:
        session_id, investigation_id = _paused_before_answer(c)
        claim_id = _pending_claim(c, investigation_id, session_id)
        decided = c.post(
            f"/v1/investigations/{investigation_id}/decisions",
            headers={SESSION_HEADER: session_id},
            json={
                "actions": [{"type": "confirm", "claim_id": claim_id}],
                "keys": {"anthropic_api_key": secret},
            },
        )
        assert decided.status_code == 202
        _wait(c, investigation_id, session_id)

        # `ask` checks keys too (with none supplied); the decision is the last call.
        assert seen[-1] == {"anthropic": secret}
        assert _read(c, investigation_id, session_id)["status"] == "answered"
        headers = {SESSION_HEADER: session_id}
        for url in (
            f"/v1/investigations/{investigation_id}",
            f"/v1/investigations/{investigation_id}/trace",
        ):
            assert secret not in c.get(url, headers=headers).text
