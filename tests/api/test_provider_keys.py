"""Keys sent with a question are used for that run only (step 261).

A key must not reach the database, the logs or the export, and a run with no key for
a tier stops before any model call.
"""

from decimal import Decimal
from time import sleep
from typing import Any
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text
from sqlalchemy.orm import Session
from structlog.testing import capture_logs

from substantiate.api.app import create_app
from substantiate.api.composition import build_run_investigation
from substantiate.api.investigations import SESSION_HEADER
from substantiate.domain.budget import Usage
from substantiate.domain.enums import AnswerStatus
from substantiate.llm.keys import MissingKeyError
from substantiate.orchestration.run import InvestigationResult
from substantiate.settings import Settings

API_KEY = "a" * 40  # a placeholder: the server only checks that the key matches
OPENAI = "sk-openai-VALUE-0123456789abcdef"
TAVILY = "tvly-VALUE-0123456789abcdef"


def _result() -> InvestigationResult:
    return InvestigationResult(
        answer="Verified: done.",
        answer_status=AnswerStatus.STRONG,
        claims=(),
        gaps=(),
        trace=(),
        spent=Usage(calls=1, cost_usd=Decimal("0.01")),
    )


def _recording_runner(seen: list[dict[str, Any]]):
    def runner(
        investigation_id: UUID,
        session_id: UUID,
        query: str,
        on_stage,
        source: str = "all",
        *,
        keys: dict[str, str] | None = None,
        cancelled=None,
    ) -> InvestigationResult:
        seen.append(dict(keys or {}))
        on_stage({"event": "end", "node": "answer", "agent": "x", "claim": None})
        return _result()

    return runner


HEADERS = {"X-API-Key": API_KEY}


def test_request_keys_reach_the_run_and_stay_out_of_db_logs_and_export(
    migrated_engine: Engine,
) -> None:
    seen: list[dict[str, Any]] = []
    app = create_app(
        migrated_engine,
        api_keys=frozenset({API_KEY}),
        runner=_recording_runner(seen),
    )
    with TestClient(app) as client, capture_logs() as logs:
        session = client.post("/v1/sessions", headers=HEADERS).json()["id"]
        response = client.post(
            f"/v1/sessions/{session}/ask",
            headers=HEADERS,
            json={
                "query": "q",
                "keys": {"openai_api_key": OPENAI, "tavily_api_key": TAVILY},
            },
        )
        investigation = response.json()["investigation_id"]
        for _ in range(200):
            record = client.get(
                f"/v1/investigations/{investigation}",
                headers=HEADERS | {SESSION_HEADER: session},
            ).json()
            if record["status"] != "running":
                break
            sleep(0.05)
        export = client.get(
            f"/v1/investigations/{investigation}/export",
            headers=HEADERS | {SESSION_HEADER: session},
        )

    assert seen == [{"openai": OPENAI, "tavily": TAVILY}]
    with Session(migrated_engine) as db:
        stored = db.execute(text("select * from session.investigations")).all()
    assert OPENAI not in repr(stored)
    assert TAVILY not in repr(stored)
    assert OPENAI not in repr(logs)
    assert TAVILY not in repr(logs)
    assert OPENAI not in export.text
    assert TAVILY not in export.text


def test_a_validation_error_does_not_echo_the_keys(migrated_engine: Engine) -> None:
    app = create_app(
        migrated_engine,
        api_keys=frozenset({API_KEY}),
        runner=_recording_runner([]),
    )
    with TestClient(app) as client:
        session = client.post("/v1/sessions", headers=HEADERS).json()["id"]
        refused = client.post(
            f"/v1/sessions/{session}/ask",
            headers=HEADERS,
            json={
                "query": "q",
                "review_before_answer": True,  # needs review: a model-level error
                "keys": {"openai_api_key": OPENAI},
            },
        )

    assert refused.status_code == 422
    assert OPENAI not in refused.text


def test_a_run_with_no_key_for_a_tier_stops_before_any_model_call(
    migrated_engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    for var in ("OPENAI_API_KEY", "ANTHROPIC_API_KEY", "GEMINI_API_KEY"):
        monkeypatch.delenv(var, raising=False)

    def no_call(**_kwargs: Any) -> None:
        raise AssertionError("a model was called without a key")

    import litellm

    monkeypatch.setattr(litellm, "completion", no_call)
    # Stands in for the local embedder: the ml group (torch) is not installed in CI.
    monkeypatch.setattr(
        "substantiate.api.composition._embedder", lambda device: object()
    )
    settings = Settings(
        _env_file=None,
        database_url="postgresql://u:p@localhost/substantiate_test",
        embedding_device="cpu",
    )
    runner = build_run_investigation(settings, migrated_engine)

    from uuid import uuid4

    with pytest.raises(MissingKeyError, match="GEMINI_API_KEY|OPENAI_API_KEY"):
        runner(uuid4(), uuid4(), "q", lambda _stage: None)
