"""Open-web evaluation mode: live search and fetch, recorded, then replayed.

In RECORD mode the investigation's HTTP client talks to the network and saves each
response under a directory, keyed by method, URL and body. In REPLAY mode it
reads only those files. A request that was never recorded fails, so a replay can
never quietly go to the live web.

The mode changes only the transport. Workers, providers and the fetch guards
are the production ones, which take an `httpx.Client` as a parameter. The
composition root (api.composition) builds the client that the API uses; an
evaluation builds this one instead.
"""

import hashlib
from enum import StrEnum
from pathlib import Path

import httpx

from substantiate.http_replay import RecordReplayTransport

HTTP_TIMEOUT_SECONDS = 30.0


class WebMode(StrEnum):
    RECORD = "record"
    REPLAY = "replay"


def open_web_client(
    mode: WebMode,
    directory: Path,
    *,
    inner: httpx.BaseTransport | None = None,
) -> httpx.Client:
    """An httpx client whose responses are saved in `directory`.

    `inner` is the transport that does the live request. The default is the
    network. Tests pass a mock. It is not used in REPLAY mode.
    """
    transport = RecordReplayTransport(
        inner=inner or httpx.HTTPTransport(),
        directory=directory,
        replay_only=mode is WebMode.REPLAY,
    )
    return httpx.Client(
        transport=transport, timeout=HTTP_TIMEOUT_SECONDS, follow_redirects=False
    )


def recorded_count(directory: Path) -> int:
    return sum(1 for _ in directory.glob("*.json"))


def snapshot_digest(directory: Path) -> str:
    """SHA-256 over every recorded response, in name order. Two runs that used the
    same snapshot give the same digest, so a result can be tied to its inputs."""
    digest = hashlib.sha256()
    for path in sorted(directory.glob("*.json")):
        digest.update(path.name.encode("utf-8"))
        digest.update(path.read_bytes())
    return digest.hexdigest()
