"""Step 266: read-only replay of recorded investigations through the API routes.

The recording is a real finished run (scripted model, stored evidence, see conftest),
snapshotted through the same read port the routes use. The replay app is then built
with the database engine and the network both refused, so any call to either fails
the test.
"""

import socket
from uuid import UUID

import pytest
from fastapi.testclient import TestClient

from substantiate.api import composition, recording
from substantiate.api.investigations import SESSION_HEADER
from substantiate.api.replay import REPLAY_SESSION_ID, ReplayStore, normalise

QUERY = "does tool X support JSON output"


def test_normalise_ignores_case_spacing_and_final_punctuation() -> None:
    assert normalise("  Does Tool X support   JSON output? ") == normalise(QUERY)


def test_recording_round_trips_through_its_file(
    recorded: recording.RecordedInvestigation, tmp_path
) -> None:
    path = tmp_path / "tool-x.json"
    recording.save(recorded, path)
    assert recording.load(path) == recorded
    assert recorded.record.answer
    assert recorded.claims and recorded.trace and recorded.evidence


def test_store_refuses_two_recordings_with_the_same_investigation(
    recorded: recording.RecordedInvestigation,
) -> None:
    with pytest.raises(ValueError, match="duplicate investigation id"):
        ReplayStore([recorded, recorded])


def test_recorded_run_is_served_with_no_database_and_no_network(
    recorded: recording.RecordedInvestigation,
    tmp_path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    recording.save(recorded, tmp_path / "replay" / "investigations" / "tool-x.json")
    monkeypatch.setenv("REPLAY_DIR", str(tmp_path / "replay"))

    def refused(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("replay touched the network or the database")

    monkeypatch.setattr(socket.socket, "connect", refused)
    monkeypatch.setattr(composition, "make_engine", refused)

    with TestClient(composition.replay_app()) as client:
        session_id = client.post("/v1/sessions").json()["id"]
        assert session_id == str(REPLAY_SESSION_ID)

        asked = client.post(
            f"/v1/sessions/{session_id}/ask",
            json={"query": "  does TOOL x support JSON output?  "},
        )
        assert asked.status_code == 202
        investigation_id = asked.json()["investigation_id"]
        assert investigation_id == str(recorded.record.investigation.id)
        headers = {SESSION_HEADER: session_id}

        detail = client.get(f"/v1/investigations/{investigation_id}", headers=headers)
        assert detail.status_code == 200
        assert detail.json()["status"] == "answered"
        assert detail.json()["answer"] == recorded.record.answer

        claims = client.get(
            f"/v1/investigations/{investigation_id}/claims", headers=headers
        ).json()
        cited = [v["evidence_id"] for claim in claims for v in claim["relationships"]]
        assert cited
        assert client.get(f"/v1/evidence/{cited[0]}").status_code == 200

        trace = client.get(
            f"/v1/investigations/{investigation_id}/trace", headers=headers
        ).json()
        assert trace[-1]["stage"] == "answer"

        export = client.get(
            f"/v1/investigations/{investigation_id}/export", headers=headers
        )
        assert export.status_code == 200
        markdown = client.get(
            f"/v1/investigations/{investigation_id}/export?format=markdown",
            headers=headers,
        )
        assert "## Sources" in markdown.text

        # Read-only: no review is pending, and no decision is accepted.
        assert (
            client.get(
                f"/v1/investigations/{investigation_id}/review", headers=headers
            ).status_code
            == 404
        )
        decided = client.post(
            f"/v1/investigations/{investigation_id}/decisions",
            headers=headers,
            json={"actions": [{"type": "confirm", "claim_id": cited[0]}]},
        )
        assert decided.status_code == 409
        assert decided.json()["detail"] == "replay is read-only"

        unknown = client.post(
            f"/v1/sessions/{session_id}/ask", json={"query": "an unrecorded question"}
        )
        assert unknown.status_code == 404
        assert (
            unknown.json()["detail"]
            == "Replay mode answers only the recorded questions. Ask one of those."
        )

        other = client.post(f"/v1/sessions/{UUID(int=1)}/ask", json={"query": QUERY})
        assert other.status_code == 404

        assert client.delete(f"/v1/sessions/{session_id}").json() == {
            "id": session_id,
            "status": "closed",
            "purged_investigations": 0,
        }
        assert client.delete(f"/v1/sessions/{UUID(int=1)}").status_code == 404
