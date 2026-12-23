from collections.abc import Iterator
from types import SimpleNamespace
from uuid import UUID

import gradio as gr
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine

from substantiate.api.app import create_app
from substantiate.settings import Settings
from substantiate.ui.app import build_app
from substantiate.ui.client import ApiClient
from substantiate.ui.flow import POLL_SECONDS, Snapshot, ask_stream

QUERY = "does tool X support JSON output"


@pytest.fixture
def api(
    migrated_engine: Engine, stored: tuple[UUID, UUID], stored_pipeline: SimpleNamespace
) -> Iterator[ApiClient]:
    runner = stored_pipeline.runner(migrated_engine, stored)
    with TestClient(create_app(migrated_engine, runner=runner)) as client:
        yield ApiClient(client)


def test_question_streams_progress_and_ends_with_a_checked_answer(
    api: ApiClient,
) -> None:
    snapshots = list(ask_stream(api, QUERY, None, [], poll_seconds=0.01))

    final = snapshots[-1]
    assert final.status.startswith("Answered (strong)")
    assert final.answer.startswith("Verified:")
    assert final.session_id is not None
    assert len(final.claims) == 2  # one row per verdict: the two passages
    assert {row[3] for row in final.claims} == {
        "doi:10.1000/tool-x-paper",
        "doi:10.1000/tool-x-docs",
    }
    assert len(final.choices) == 2
    assert final.cost.startswith("Spent $")
    assert final.chat[-1] == {"role": "assistant", "content": final.answer}


def test_follow_up_reuses_the_session(api: ApiClient) -> None:
    first = list(ask_stream(api, QUERY, None, [], poll_seconds=0.01))[-1]

    follow = list(
        ask_stream(
            api,
            "and does it cite its source?",
            first.session_id,
            first.chat,
            poll_seconds=0.01,
        )
    )[-1]

    assert follow.session_id == first.session_id
    assert len(follow.chat) == 4  # two exchanges kept


def test_blank_question_is_refused_without_a_call(api: ApiClient) -> None:
    [only] = list(ask_stream(api, "   ", None, [], poll_seconds=0.01))

    assert isinstance(only, Snapshot)
    assert only.status == "Type a question first."
    assert only.session_id is None


def test_blocks_build_without_starting_a_run(api: ApiClient) -> None:
    assert isinstance(build_app(api), gr.Blocks)


def test_default_poll_interval_stays_under_half_the_api_rate_limit() -> None:
    # The UI polls the investigation status; the API limit is per minute and is
    # shared with the ask and evidence calls, so polling must use at most half of it.
    limit = Settings.model_fields["rate_limit_per_minute"].default
    assert limit / 2 >= 60 / POLL_SECONDS
