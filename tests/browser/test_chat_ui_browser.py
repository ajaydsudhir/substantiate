"""Browser check of the chat frontend (step 262), run against the real API.

Skipped unless SUBSTANTIATE_CHROME_PATH names a Chromium binary and the test database
is set. It serves the app on a local port, asks one question through the page, and
checks the answer, the escaping, the trace, the cost bar, the page image with its box,
and the key handling. Results are recorded by hand in the project notes.
"""

import base64
import json
import os
import socket
import struct
import subprocess
import threading
import time
import zlib
from collections.abc import Iterator
from datetime import date
from pathlib import Path
from uuid import UUID, uuid4

import httpx
import pytest
import uvicorn
from sqlalchemy import Engine
from sqlalchemy.orm import Session
from websockets.sync.client import connect

from substantiate.api.app import create_app
from substantiate.api.recording import RecordedInvestigation
from substantiate.domain.enums import Modality, SourceType
from substantiate.domain.evidence import (
    BoundingBox,
    Evidence,
    Location,
    Source,
    content_hash,
)
from substantiate.ingestion.page_store import PageStore
from substantiate.storage.repositories import EvidenceRepository, SourceRepository

CHROME = os.environ.get("SUBSTANTIATE_CHROME_PATH", "")
KEY = "k" * 40  # a placeholder access key for the local run
XSS_TEXT = 'Table 2 reports 41.5 percent <img src=x onerror="window.__xss=1">.'
pytestmark = pytest.mark.skipif(
    not CHROME or not os.environ.get("SUBSTANTIATE_TEST_DATABASE_URL"),
    reason="set SUBSTANTIATE_CHROME_PATH and SUBSTANTIATE_TEST_DATABASE_URL",
)


def _png(width: int = 200, height: int = 120) -> bytes:
    """A valid white PNG, so the browser draws it."""
    row = b"\x00" + b"\xff\xff\xff" * width
    raw = row * height

    def chunk(kind: bytes, data: bytes) -> bytes:
        body = kind + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body))

    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", zlib.compress(raw))
        + chunk(b"IEND", b"")
    )


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def _seed_table_with_page(engine: Engine, store: PageStore) -> UUID:
    source = Source(
        id=uuid4(),
        source_type=SourceType.PEER_REVIEWED_PAPER,
        origin=f"doi:10.1000/{uuid4().hex[:8]}",
        published_on=date(2025, 3, 1),
    )
    store.save_page(source.id, 1, _png())
    evidence = Evidence(
        id=uuid4(),
        source_id=source.id,
        content=XSS_TEXT,
        modality=Modality.TABLE,
        location=Location(page=1, section="Results"),
        bbox=BoundingBox(x0=10, y0=20, x1=110, y1=40),
        extraction_method="docling",
        content_hash=content_hash(XSS_TEXT),
    )
    with Session(engine) as db:
        SourceRepository(db).get_or_add(source)
        stored, _ = EvidenceRepository(db).get_or_add(evidence)
        db.commit()
    return stored.id


class Page:
    """Minimal DevTools client: one page target, synchronous calls."""

    def __init__(self, ws_url: str) -> None:
        self._ws = connect(ws_url, max_size=None)
        self._next = 0

    def call(self, method: str, **params):
        self._next += 1
        ident = self._next
        self._ws.send(json.dumps({"id": ident, "method": method, "params": params}))
        while True:
            reply = json.loads(self._ws.recv())
            if reply.get("id") == ident:
                if "error" in reply:
                    raise RuntimeError(reply["error"])
                return reply["result"]

    def run(self, expression: str):
        result = self.call(
            "Runtime.evaluate",
            expression=expression,
            returnByValue=True,
            awaitPromise=True,
        )
        if "exceptionDetails" in result:
            raise RuntimeError(result["exceptionDetails"])
        return result["result"].get("value")

    def wait_for(self, expression: str, seconds: float = 60) -> None:
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            if self.run(expression):
                return
            time.sleep(0.3)
        raise AssertionError(f"timed out waiting for {expression}")

    def close(self) -> None:
        self._ws.close()


@pytest.fixture
def served(
    migrated_engine: Engine, stored_pipeline, stored, tmp_path: Path
) -> Iterator[str]:
    yield from _serve(
        migrated_engine, stored_pipeline, stored, tmp_path, conflict=False
    )


@pytest.fixture
def served_conflict(
    migrated_engine: Engine, stored_pipeline, stored, tmp_path: Path
) -> Iterator[str]:
    """The manual contradicts the claim, so a review-mode run pauses (step 263)."""
    yield from _serve(migrated_engine, stored_pipeline, stored, tmp_path, conflict=True)


def _serve(
    migrated_engine: Engine,
    stored_pipeline,
    stored,
    tmp_path: Path,
    *,
    conflict: bool,
) -> Iterator[str]:
    store = PageStore(tmp_path / "pages")
    image_id = _seed_table_with_page(migrated_engine, store)
    runner = stored_pipeline.runner(
        migrated_engine, (image_id, stored[1]), conflict=conflict
    )
    app = create_app(
        migrated_engine,
        runner=runner,
        page_store=store,
        api_keys=frozenset({KEY}),
    )
    port = _free_port()
    server = uvicorn.Server(
        uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning")
    )
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    for _ in range(100):
        if server.started:
            break
        time.sleep(0.05)
    yield f"http://127.0.0.1:{port}"
    server.should_exit = True
    thread.join(timeout=10)


@pytest.fixture
def page(tmp_path: Path) -> Iterator[Page]:
    debug_port = _free_port()
    profile = tmp_path / "chrome-profile"
    process = subprocess.Popen(
        [
            CHROME,
            "--headless=new",
            "--no-sandbox",
            "--disable-gpu",
            f"--remote-debugging-port={debug_port}",
            f"--user-data-dir={profile}",
            "about:blank",
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        targets: list = []
        for _ in range(100):
            try:
                targets = httpx.get(f"http://127.0.0.1:{debug_port}/json/list").json()
                if any(t["type"] == "page" for t in targets):
                    break
            except httpx.HTTPError:
                pass
            time.sleep(0.1)
        ws_url = next(t["webSocketDebuggerUrl"] for t in targets if t["type"] == "page")
        client = Page(ws_url)
        yield client
        client.close()
    finally:
        process.terminate()
        process.wait(timeout=10)


def test_chat_page_answers_with_evidence_escaping_and_key_handling(
    served: str, page: Page
) -> None:
    page.call("Page.enable")
    page.call("Runtime.enable")
    page.call("Page.navigate", url=f"{served}/app/legacy/")
    page.wait_for(
        "document.readyState === 'complete' && !!document.getElementById('ask')"
    )

    page.run(
        f"document.getElementById('access-key').value = '{KEY}';"
        "document.getElementById('save-keys').click();"
    )
    page.run(
        "document.getElementById('question').value = 'does tool X support JSON output';"
        "document.getElementById('ask').click();"
    )
    page.wait_for(
        "['answered','failed'].includes(document.getElementById('status-value').textContent)"
    )
    status = page.run("document.getElementById('status-value').textContent")
    answer = page.run(
        "document.querySelector('#chat .message.answer')?.textContent || ''"
    )
    escaped_image = page.run("document.querySelectorAll('#chat img').length")
    xss_ran = page.run("window.__xss === undefined")
    claims = page.run("document.querySelectorAll('#claims li.claim').length")
    trace = page.run("document.querySelectorAll('#trace li').length")
    cost = page.run("document.getElementById('cost-value').textContent")
    session_key = page.run(
        "sessionStorage.getItem('substantiate.accessKey') === '" + KEY + "'"
    )
    local_storage = page.run("localStorage.length")

    page.run("document.querySelector('button.icon').click();")
    items = page.run("document.querySelectorAll('#evidence .evidence-item').length")
    # The claim has two evidence items; open each until the one with the page image.
    for index in range(items):
        page.run(
            f"document.querySelectorAll('#evidence .evidence-item')[{index}].click();"
        )
        time.sleep(0.5)
        if page.run("!!document.querySelector('#evidence .page-image')"):
            break
    page.wait_for(
        "document.querySelector('#evidence .page-image') && "
        "document.querySelector('#evidence .page-image').complete && "
        "document.querySelector('#evidence .page-image').naturalWidth > 0"
    )
    evidence_text = page.run(
        "document.querySelector('#evidence blockquote').textContent"
    )
    evidence_images = page.run("document.querySelectorAll('#evidence img').length")
    icons = page.run("document.querySelectorAll('#claims button.icon').length")
    boxes = page.run("document.querySelectorAll('#evidence .box').length")
    page.call(
        "Emulation.setDeviceMetricsOverride",
        width=1200,
        height=1400,
        deviceScaleFactor=1,
        mobile=False,
    )
    screenshot = page.call(
        "Page.captureScreenshot", format="png", captureBeyondViewport=True
    )

    results = Path(__file__).resolve().parents[2] / "docs" / "results"
    results.mkdir(parents=True, exist_ok=True)
    (results / "chat_ui.png").write_bytes(base64.b64decode(screenshot["data"]))

    assert status == "answered"
    assert "Tool X supports JSON output." in answer
    assert escaped_image == 0  # the page never builds an img from server text
    assert xss_ran is True
    assert claims >= 1
    assert trace >= 1
    assert "USD" in cost
    assert session_key is True
    assert local_storage == 0
    assert "<img src=x" in evidence_text  # the markup shows as plain text
    assert evidence_images == 1  # only the page image, not the markup
    assert boxes == 1
    assert icons == claims  # one evidence icon per claim
    assert items >= 1


def test_review_panel_shows_a_pause_and_takes_a_selection_then_a_confirmation(
    served_conflict: str, page: Page
) -> None:
    page.call("Page.enable")
    page.call("Runtime.enable")
    page.call("Page.navigate", url=f"{served_conflict}/app/legacy/")
    page.wait_for(
        "document.readyState === 'complete' && !!document.getElementById('ask')"
    )
    page.run(
        f"document.getElementById('access-key').value = '{KEY}';"
        "document.getElementById('save-keys').click();"
        "document.getElementById('review-mode').checked = true;"
        "document.getElementById('question').value = 'does tool X support JSON output';"
        "document.getElementById('ask').click();"
    )

    # One pause: the panel opens with the claim and its candidate evidence.
    page.wait_for("!document.getElementById('review').hidden")
    heading = page.run("document.querySelector('#review h3').textContent")
    candidates = page.run("document.querySelectorAll('#review .candidate').length")
    assert "conflicting evidence" in heading
    assert candidates >= 2

    # One selection: use the supporting candidate.
    page.run(
        "[...document.querySelectorAll('#review .candidate')]"
        ".find(c => c.textContent.includes('supports'))"
        ".querySelectorAll('button')[1].click();"
    )
    # The page clears the panel once the decision is accepted (the old pause is gone).
    page.wait_for("document.getElementById('review').hidden")
    # The resumed run may pause again (sufficiency): confirm the claim then.
    page.wait_for(
        "document.getElementById('status-value').textContent === 'answered' || "
        "(!document.getElementById('review').hidden && "
        "[...document.querySelectorAll('#review button')]"
        ".some(b => b.textContent === 'Confirm sufficient'))"
    )
    if page.run("document.getElementById('status-value').textContent !== 'answered'"):
        page.run(
            "[...document.querySelectorAll('#review button')]"
            ".find(b => b.textContent === 'Confirm sufficient').click();"
        )
    page.wait_for("document.getElementById('status-value').textContent === 'answered'")

    trace = page.run("document.querySelectorAll('#trace li').length")
    panel_hidden = page.run("document.getElementById('review').hidden")
    assert panel_hidden is True
    assert trace >= 1


@pytest.fixture
def replay_served(
    recorded: RecordedInvestigation, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Iterator[str]:
    """The read-only replay app (step 266) serving one recording on a local port."""
    from substantiate.api import composition, recording

    folder = tmp_path / "replay"
    recording.save(recorded, folder / "investigations" / "tool-x.json")
    monkeypatch.setenv("REPLAY_DIR", str(folder))
    port = _free_port()
    server = uvicorn.Server(
        uvicorn.Config(
            composition.replay_app(), host="127.0.0.1", port=port, log_level="warning"
        )
    )
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    for _ in range(100):
        if server.started:
            break
        time.sleep(0.05)
    yield f"http://127.0.0.1:{port}"
    server.should_exit = True
    thread.join(timeout=10)


def test_replay_page_shows_the_recorded_answer_and_its_evidence(
    replay_served: str, page: Page
) -> None:
    """Step 266: no key, no database, no model. The page answers from the recording."""
    page.call("Page.enable")
    page.call("Runtime.enable")
    page.call("Page.navigate", url=f"{replay_served}/app/legacy/")
    page.wait_for(
        "document.readyState === 'complete' && !!document.getElementById('ask')"
    )
    page.run(
        "document.getElementById('question').value = 'does tool X support JSON output';"
        "document.getElementById('ask').click();"
    )
    page.wait_for(
        "['answered','failed'].includes(document.getElementById('status-value').textContent)"
    )
    status = page.run("document.getElementById('status-value').textContent")
    answer = page.run(
        "document.querySelector('#chat .message.answer')?.textContent || ''"
    )
    claims = page.run("document.querySelectorAll('#claims li.claim').length")
    page.run("document.querySelector('button.icon').click();")
    page.wait_for("document.querySelectorAll('#evidence .evidence-item').length > 0")
    page.run("document.querySelector('#evidence .evidence-item').click();")
    page.wait_for("!!document.querySelector('#evidence blockquote')")
    evidence_text = page.run(
        "document.querySelector('#evidence blockquote').textContent"
    )
    assert status == "answered"
    assert "Tool X supports JSON output." in answer
    assert claims >= 1
    assert "JSON" in evidence_text
