"""HTTP client the UI uses. Every call goes through the public API."""

import contextlib
import time
from collections.abc import Callable
from typing import Any

import httpx

API_KEY_HEADER = "X-API-Key"
# The API refuses an investigation read unless this matches its session.
SESSION_HEADER = "X-Session-ID"
# The API limits requests per minute. A 429 is retried after its Retry-After wait,
# up to this many times, and no single wait is longer than MAX_WAIT_SECONDS.
MAX_RETRIES = 5
MAX_WAIT_SECONDS = 30.0


class ApiError(Exception):
    """The API answered with an error status. The message carries the status and
    the API's short detail, never a key."""


def _retry_wait(response: httpx.Response) -> float:
    try:
        wait = float(response.headers.get("Retry-After", "1"))
    except ValueError:
        wait = 1.0
    return min(max(wait, 0.0), MAX_WAIT_SECONDS)


class ApiClient:
    def __init__(
        self,
        http: Any,
        *,
        api_key: str | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        """`http` is an httpx.Client in the app and FastAPI's TestClient in tests."""
        self._http = http
        self._headers = {API_KEY_HEADER: api_key} if api_key else {}
        self._sleep = sleep

    def _send(self, call: Callable[[], httpx.Response]) -> httpx.Response:
        response = call()
        for _ in range(MAX_RETRIES):
            if response.status_code != 429:
                break
            self._sleep(_retry_wait(response))
            response = call()
        return response

    def _check(self, response: httpx.Response) -> Any:
        if response.status_code >= 400:
            detail = ""
            with contextlib.suppress(ValueError):
                detail = str(response.json().get("detail", ""))
            raise ApiError(f"API returned {response.status_code}: {detail}".strip())
        return response.json()

    def _get(self, path: str) -> Any:
        return self._check(
            self._send(lambda: self._http.get(path, headers=self._headers))
        )

    def _post(self, path: str, body: dict[str, Any] | None = None) -> Any:
        return self._check(
            self._send(lambda: self._http.post(path, json=body, headers=self._headers))
        )

    def open_session(self) -> str:
        return str(self._post("/v1/sessions")["id"])

    def close_session(self, session_id: str) -> None:
        self._check(
            self._http.delete(f"/v1/sessions/{session_id}", headers=self._headers)
        )

    def ask(self, session_id: str, question: str, *, low_cost: bool = False) -> str:
        body = self._post(
            f"/v1/sessions/{session_id}/ask",
            {"query": question, "low_cost": low_cost},
        )
        return str(body["investigation_id"])

    def _session_get(self, path: str, session_id: str) -> Any:
        headers = {**self._headers, SESSION_HEADER: session_id}
        return self._check(self._send(lambda: self._http.get(path, headers=headers)))

    def investigation(self, investigation_id: str, session_id: str) -> dict[str, Any]:
        return dict(
            self._session_get(f"/v1/investigations/{investigation_id}", session_id)
        )

    def wait(
        self,
        investigation_id: str,
        session_id: str,
        *,
        on_progress: Callable[[dict[str, Any]], None] | None = None,
        poll_seconds: float = 2.0,
        timeout_seconds: float = 900.0,
    ) -> dict[str, Any]:
        """Poll until the run leaves `running`. Calls `on_progress` on each change."""
        deadline = time.monotonic() + timeout_seconds
        last: tuple[object, object] | None = None
        while True:
            record = self.investigation(investigation_id, session_id)
            marker = (record["stage"], record["steps"])
            if on_progress is not None and marker != last:
                on_progress(record)
            last = marker
            if record["status"] != "running":
                return record
            if time.monotonic() > deadline:
                raise ApiError("investigation did not finish in time")
            time.sleep(poll_seconds)

    def trace(self, investigation_id: str, session_id: str) -> list[dict[str, Any]]:
        return list(
            self._session_get(
                f"/v1/investigations/{investigation_id}/trace", session_id
            )
        )

    def claims(self, investigation_id: str, session_id: str) -> list[dict[str, Any]]:
        return list(
            self._session_get(
                f"/v1/investigations/{investigation_id}/claims", session_id
            )
        )

    def evidence(self, evidence_id: str) -> dict[str, Any]:
        return dict(self._get(f"/v1/evidence/{evidence_id}"))

    def image(self, url: str) -> bytes:
        response = self._send(lambda: self._http.get(url, headers=self._headers))
        if response.status_code >= 400:
            raise ApiError(f"image returned {response.status_code}")
        return response.content
