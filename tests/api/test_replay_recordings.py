"""Step 267 acceptance: the committed sample recordings replay identically, and no
recording holds a key or an auth header. No database, no model call: these read the
files in `replay/investigations` and serve them through the replay app.
"""

import json
import os
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from substantiate.api import composition
from substantiate.api.investigations import SESSION_HEADER
from substantiate.api.record_samples import SAMPLE_IDS, VISUAL_QUESTION
from substantiate.evaluation.full_run import GAPSET_ITEMS

REPO = Path(__file__).resolve().parents[2]
REPLAY = REPO / "replay"
FILES = sorted((REPLAY / "investigations").glob("*.json"))
# Header-shaped auth markers. Bare words such as "authorization" appear in filing text
# (a share repurchase authorization), so the match needs the header form.
AUTH_MARKERS = (
    re.compile(r'"?x-api-key"?\s*[:=]', re.IGNORECASE),
    re.compile(r'"?authorization"?\s*[:=]\s*"?(bearer|basic|token)\b', re.IGNORECASE),
    re.compile(r"\bbearer\s+[A-Za-z0-9._~+/-]{16,}", re.IGNORECASE),
    re.compile(r"\bapi[_-]?key\s*[:=]\s*\S{12,}", re.IGNORECASE),
)
# Provider-style key tokens. "sk-" alone matches ordinary words such as "task-specific".
KEY_SHAPED = re.compile(r"\bsk-[A-Za-z0-9_-]{20,}")


def test_the_sample_set_is_distinct_and_comes_from_the_gap_set() -> None:
    assert 8 <= len(SAMPLE_IDS) <= 10
    assert len(set(SAMPLE_IDS)) == len(SAMPLE_IDS)
    ids = {json.loads(line)["id"] for line in GAPSET_ITEMS.read_text().splitlines()}
    assert set(SAMPLE_IDS) <= ids


@pytest.mark.skipif(not FILES, reason="no recordings yet (step 267 not run)")
def test_no_recording_holds_a_key_or_an_auth_header() -> None:
    secrets = [
        value
        for name, value in os.environ.items()
        if ("KEY" in name or "TOKEN" in name or "SECRET" in name) and len(value) >= 12
    ]
    for path in FILES:
        text = path.read_text(encoding="utf-8")
        for marker in AUTH_MARKERS:
            assert not marker.search(text), f"{path.name} matches {marker.pattern!r}"
        assert not KEY_SHAPED.search(text), f"{path.name} contains a key-shaped token"
        for secret in secrets:
            assert secret not in text, f"{path.name} contains a configured key value"


@pytest.mark.skipif(not FILES, reason="no recordings yet (step 267 not run)")
def test_each_recording_replays_identically(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("REPLAY_DIR", str(REPLAY))
    recorded = {
        json.loads(path.read_text(encoding="utf-8"))["record"]["investigation"][
            "query"
        ]: json.loads(path.read_text(encoding="utf-8"))
        for path in FILES
    }
    with TestClient(composition.replay_app()) as client:
        for query, recording in recorded.items():
            session_id = client.post("/v1/sessions").json()["id"]
            asked = client.post(f"/v1/sessions/{session_id}/ask", json={"query": query})
            assert asked.status_code == 202, query
            investigation_id = asked.json()["investigation_id"]
            headers = {SESSION_HEADER: session_id}
            first = client.get(
                f"/v1/investigations/{investigation_id}", headers=headers
            )
            second = client.get(
                f"/v1/investigations/{investigation_id}", headers=headers
            )
            assert first.status_code == 200
            assert first.content == second.content
            body = first.json()
            assert body["status"] == "answered", query
            assert body["answer"] == recording["record"]["answer"], query
            assert len(
                client.get(
                    f"/v1/investigations/{investigation_id}/trace", headers=headers
                ).json()
            ) == len(recording["trace"]), query


@pytest.mark.skipif(not FILES, reason="no recordings yet (step 267 not run)")
def test_the_visual_recording_serves_its_page_images(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("REPLAY_DIR", str(REPLAY))
    path = REPLAY / "investigations" / f"{VISUAL_QUESTION.id}.json"
    recording = json.loads(path.read_text(encoding="utf-8"))
    cited = [
        item["evidence"]["id"]
        for item in recording["evidence"]
        if item["evidence"]["location"].get("image_path")
    ]
    assert cited, "the visual recording cites no evidence with a page image"
    with TestClient(composition.replay_app()) as client:
        session_id = client.post("/v1/sessions").json()["id"]
        asked = client.post(
            f"/v1/sessions/{session_id}/ask", json={"query": VISUAL_QUESTION.text}
        )
        assert asked.status_code == 202
        headers = {SESSION_HEADER: session_id}
        for evidence_id in cited:
            image = client.get(f"/v1/evidence/{evidence_id}/image", headers=headers)
            assert image.status_code == 200, evidence_id
            assert image.content.startswith(b"\x89PNG"), evidence_id
