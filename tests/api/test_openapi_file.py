import json
from pathlib import Path

from substantiate.api.openapi import OPENAPI_FILE, openapi_text

REPO_ROOT = Path(__file__).resolve().parents[2]


def test_committed_openapi_file_matches_the_app() -> None:
    assert OPENAPI_FILE == REPO_ROOT / "docs" / "openapi.json"
    committed = OPENAPI_FILE.read_text(encoding="utf-8")
    assert committed == openapi_text(), (
        "docs/openapi.json is stale: run `just openapi` and commit the result"
    )


def test_document_lists_the_public_routes() -> None:
    paths = set(json.loads(openapi_text())["paths"])

    assert "/v1/sessions/{session_id}/ask" in paths
    assert "/v1/investigations/{investigation_id}/events" in paths
    assert "/v1/evidence/{evidence_id}/image" in paths
    assert "/v1/health" in paths
