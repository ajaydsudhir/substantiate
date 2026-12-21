import hashlib
import json
import os
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from pydantic import BaseModel

from substantiate.domain.budget import Usage
from substantiate.llm.types import Completer, LLMError, RawCompletion


class ReplayMissError(LLMError):
    """Replay-only mode, and no recorded reply exists for this request."""


def request_key(
    *,
    model: str,
    prompt: str,
    schema: type[BaseModel],
    max_output_tokens: int,
    images: Sequence[bytes] = (),
) -> str:
    """Hash of everything that can change a reply. Same inputs give the same key.

    The `images` field is added only when there are images, so keys of text-only
    requests recorded before images were supported stay valid.
    """
    request: dict[str, object] = {
        "model": model,
        "prompt": prompt,
        "schema": schema.model_json_schema(),
        "max_output_tokens": max_output_tokens,
    }
    if images:
        request["images"] = [hashlib.sha256(image).hexdigest() for image in images]
    canonical = json.dumps(
        request,
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


@dataclass
class RecordReplayCompleter:
    """Completer that stores each reply on disk and returns it on later requests.

    It sits below the tier mapping, so the key includes the concrete model id.
    A replayed reply returns the usage recorded with it, so budgets and metrics
    match the original run. The budget is still charged for that usage.
    """

    inner: Completer
    directory: Path
    replay_only: bool = False

    def __post_init__(self) -> None:
        self.directory.mkdir(parents=True, exist_ok=True)

    def complete(
        self,
        *,
        model: str,
        prompt: str,
        schema: type[BaseModel],
        max_output_tokens: int,
        images: Sequence[bytes] = (),
    ) -> RawCompletion:
        key = request_key(
            model=model,
            prompt=prompt,
            schema=schema,
            max_output_tokens=max_output_tokens,
            images=images,
        )
        path = self.directory / f"{key}.json"
        if path.exists():
            return _read(path)
        if self.replay_only:
            raise ReplayMissError(f"no recorded reply for {model} (key {key[:12]})")

        raw = self.inner.complete(
            model=model,
            prompt=prompt,
            schema=schema,
            max_output_tokens=max_output_tokens,
            images=images,
        )
        _write_atomic(path, raw)
        return raw


def _read(path: Path) -> RawCompletion:
    data = json.loads(path.read_text(encoding="utf-8"))
    return RawCompletion(text=data["text"], usage=Usage.model_validate(data["usage"]))


def _write_atomic(path: Path, raw: RawCompletion) -> None:
    """Write to a temporary file, then rename, so a crash never leaves half a file."""
    payload = {"text": raw.text, "usage": raw.usage.model_dump(mode="json")}
    temporary = path.with_suffix(".json.tmp")
    temporary.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    os.replace(temporary, path)
