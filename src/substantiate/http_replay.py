"""Record and replay HTTP responses for search and fetch.

A recorded response is a snapshot: a later run gets the same bytes, so live
results that drift do not change an evaluation.

Only the method, URL and body are part of the key. Request headers are not:
they often carry API keys, which must never reach the key or the disk. Only the
status, content type and body are stored.
"""

import base64
import hashlib
import json
import os
from pathlib import Path

import httpx


class ReplayMissError(Exception):
    """Replay-only mode, and no recorded response exists for this request."""


def request_key(request: httpx.Request) -> str:
    body_digest = hashlib.sha256(request.read()).hexdigest()
    material = f"{request.method} {request.url}\n{body_digest}"
    return hashlib.sha256(material.encode("utf-8")).hexdigest()


class RecordReplayTransport(httpx.BaseTransport):
    """Transport that answers from disk when it can, and records otherwise."""

    def __init__(
        self,
        *,
        inner: httpx.BaseTransport,
        directory: Path,
        replay_only: bool = False,
    ) -> None:
        self._inner = inner
        self._directory = directory
        self._replay_only = replay_only
        directory.mkdir(parents=True, exist_ok=True)

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        path = self._directory / f"{request_key(request)}.json"
        if path.exists():
            return _read(path, request)
        if self._replay_only:
            raise ReplayMissError(f"no recorded response for {request.url}")

        response = self._inner.handle_request(request)
        body = response.read()
        response.close()
        record = {
            "status_code": response.status_code,
            "content_type": response.headers.get("content-type"),
            "body": base64.b64encode(body).decode("ascii"),
        }
        # Only successes are kept: a 429 or 5xx must not replay on every later run.
        if 200 <= response.status_code < 300:
            _write_atomic(path, record)
        return _response(record, request)


def _response(record: dict[str, object], request: httpx.Request) -> httpx.Response:
    headers = {}
    if record["content_type"] is not None:
        headers["content-type"] = str(record["content_type"])
    return httpx.Response(
        int(str(record["status_code"])),
        headers=headers,
        content=base64.b64decode(str(record["body"])),
        request=request,
    )


def _read(path: Path, request: httpx.Request) -> httpx.Response:
    record: dict[str, object] = json.loads(path.read_text(encoding="utf-8"))
    return _response(record, request)


def _write_atomic(path: Path, record: dict[str, object]) -> None:
    temporary = path.with_suffix(".json.tmp")
    temporary.write_text(json.dumps(record, indent=2), encoding="utf-8")
    os.replace(temporary, path)
