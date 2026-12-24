"""Helpers for JSON Lines files that runs append to and resume from."""

import os
from pathlib import Path


def start_fresh_line(path: Path) -> None:
    """Add a newline when the file ends in a cut-off record.

    A crash can stop a write halfway, leaving a last line with no newline. The next
    record appended would then join it and both would be unreadable, so the new
    record would be lost and redone on the next run. Call this before opening the
    file in append mode.
    """
    if not path.exists() or path.stat().st_size == 0:
        return
    with path.open("rb") as handle:
        handle.seek(-1, os.SEEK_END)
        ends_clean = handle.read(1) == b"\n"
    if not ends_clean:
        with path.open("a", encoding="utf-8") as handle:
            handle.write("\n")
