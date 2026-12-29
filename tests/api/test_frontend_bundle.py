"""The React bundle at /app/ and its headers (frontend plan 6.7)."""

import re

from fastapi.testclient import TestClient

from substantiate.api.app import create_app

KEY = "k" * 40


def _client() -> TestClient:
    return TestClient(create_app(api_keys=frozenset({KEY})))


def test_bundle_shell_and_its_script_are_served_without_a_key() -> None:
    with _client() as client:
        page = client.get("/app/")
        assert page.status_code == 200
        assert '<div id="root">' in page.text
        script_src = re.search(r'<script type="module"[^>]*src="([^"]+)"', page.text)
        assert script_src is not None
        script = client.get(script_src.group(1))

    assert script.status_code == 200


def test_bundle_page_has_no_inline_script_or_style() -> None:
    with _client() as client:
        page = client.get("/app/")

    # The CSP forbids inline script, so the shell must not contain any.
    assert "<script>" not in page.text
    assert not re.search(r"<script(?![^>]*\bsrc=)", page.text)


def test_bundle_responses_carry_the_content_security_policy() -> None:
    with _client() as client:
        page = client.get("/app/")

    csp = page.headers["content-security-policy"]
    assert "default-src 'self'" in csp
    assert "script-src 'self'" in csp
    assert "'unsafe-eval'" not in csp
    assert "'unsafe-inline'" in csp.split("style-src", 1)[1]
    assert "script-src 'self' 'unsafe-inline'" not in csp
    assert "frame-ancestors 'none'" in csp
    assert page.headers["x-content-type-options"] == "nosniff"


def test_legacy_ui_is_served_under_the_same_policy() -> None:
    with _client() as client:
        page = client.get("/app/legacy/")

    assert page.status_code == 200
    assert "Substantiate" in page.text
    assert "content-security-policy" in page.headers


def test_api_responses_do_not_get_frontend_headers() -> None:
    with _client() as client:
        health = client.get("/v1/health")

    assert health.status_code == 200
    assert "content-security-policy" not in health.headers
