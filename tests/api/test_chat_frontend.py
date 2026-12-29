"""Rules the legacy chat frontend must keep (step 262). Browser check is separate."""

import re
from pathlib import Path

from fastapi.testclient import TestClient

from substantiate.api.app import create_app

# The legacy UI moved here in Stage 2; the React bundle lives in `web/` (built output).
WEB = Path(__file__).resolve().parents[2] / "src" / "substantiate" / "web_legacy"
# Each of these would render server text as HTML, or would keep a key beyond the tab.
UNSAFE_IN_SCRIPT = (
    "innerHTML",
    "outerHTML",
    "insertAdjacentHTML",
    "document.write",
    "eval(",
    "new Function",
    "localStorage",
    "document.cookie",
)


def test_frontend_pages_are_served_without_a_key() -> None:
    with TestClient(create_app(api_keys=frozenset({"k" * 40}))) as client:
        page = client.get("/app/legacy/")
        script = client.get("/app/legacy/app.js")
        style = client.get("/app/legacy/style.css")

    assert page.status_code == 200
    assert "Substantiate" in page.text
    assert script.status_code == 200
    assert style.status_code == 200


def test_script_never_renders_text_as_html() -> None:
    script = (WEB / "app.js").read_text(encoding="utf-8")

    for pattern in UNSAFE_IN_SCRIPT:
        assert pattern not in script, pattern


def test_keys_are_kept_in_session_storage_only() -> None:
    script = (WEB / "app.js").read_text(encoding="utf-8")

    assert "sessionStorage" in script
    assert "localStorage" not in script


def test_review_panel_reads_and_posts_to_the_review_routes() -> None:
    script = (WEB / "app.js").read_text(encoding="utf-8")
    page = (WEB / "index.html").read_text(encoding="utf-8")

    assert 'id="review"' in page
    assert "/review`" in script
    assert "/decisions`" in script
    for action in ('"select"', '"drop"', '"search"', '"confirm"'):
        assert action in script, action


def test_page_carries_no_key_value() -> None:
    page = (WEB / "index.html").read_text(encoding="utf-8")

    # Inputs for keys are empty in the markup; the select's options may keep values.
    assert not re.search(r"<input[^>]*\bvalue=", page)
