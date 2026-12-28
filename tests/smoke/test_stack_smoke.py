"""Smoke tests for a running self-hosted stack (step 273, compose.prod.yaml).

No database and no model call are made by the default checks. Set the environment:

  SMOKE_BASE_URL   the stack, for example https://localhost (required; without it the
                   module is skipped)
  SMOKE_API_KEY    one of the stack's API_KEYS (optional; without it the question check
                   is skipped, because it spends money from the stack's provider keys)
  SMOKE_VERIFY_TLS "1" to verify the certificate (default off: Caddy's internal CA
                   on localhost is not in the trust store)

Health, the auth gate and the chat page always run when the stack URL is set.
"""

import os
import time
from collections.abc import Iterator

import httpx
import pytest

BASE = os.environ.get("SMOKE_BASE_URL", "").rstrip("/")
KEY = os.environ.get("SMOKE_API_KEY", "")
VERIFY = os.environ.get("SMOKE_VERIFY_TLS") == "1"
QUESTION = "Does chain-of-thought prompting improve arithmetic reasoning in LLMs?"
TERMINAL = {"answered", "failed"}
QUESTION_TIMEOUT_SECONDS = 600.0

pytestmark = [
    pytest.mark.smoke,
    pytest.mark.skipif(not BASE, reason="SMOKE_BASE_URL is not set: no stack to check"),
]


@pytest.fixture(scope="module")
def client() -> Iterator[httpx.Client]:
    with httpx.Client(base_url=BASE, verify=VERIFY, timeout=30.0) as http:
        yield http


def test_health_is_up(client: httpx.Client) -> None:
    response = client.get("/v1/health")
    assert response.status_code == 200, response.text


def test_the_api_refuses_a_request_without_a_key(client: httpx.Client) -> None:
    assert client.post("/v1/sessions").status_code == 401


def test_a_wrong_key_is_refused(client: httpx.Client) -> None:
    wrong = {"X-API-Key": "not-a-configured-key-0000000000000000"}
    assert client.post("/v1/sessions", headers=wrong).status_code == 401


def test_the_chat_frontend_is_served(client: httpx.Client) -> None:
    response = client.get("/app/")
    assert response.status_code == 200
    assert "<html" in response.text.lower()


@pytest.mark.skipif(not KEY, reason="SMOKE_API_KEY is not set: question check skipped")
def test_one_question_runs_to_an_answer(client: httpx.Client) -> None:
    headers = {"X-API-Key": KEY}
    session = client.post("/v1/sessions", headers=headers)
    assert session.status_code == 201, session.text
    session_id = session.json()["id"]
    asked = client.post(
        f"/v1/sessions/{session_id}/ask",
        headers=headers,
        json={"query": QUESTION},
    )
    assert asked.status_code == 202, asked.text
    investigation_id = asked.json()["investigation_id"]
    deadline = time.monotonic() + QUESTION_TIMEOUT_SECONDS
    status = "running"
    while time.monotonic() < deadline:
        detail = client.get(
            f"/v1/investigations/{investigation_id}",
            headers={**headers, "X-Session-ID": session_id},
        )
        assert detail.status_code == 200, detail.text
        status = detail.json()["status"]
        if status in TERMINAL:
            break
        time.sleep(5)
    assert status == "answered", f"investigation ended as {status!r}"
