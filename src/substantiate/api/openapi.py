"""Writes the OpenAPI document to docs/openapi.json. CI fails if the file is stale.

uv run python -m substantiate.api.openapi
"""

import json
from pathlib import Path

from substantiate.api.app import create_app

OPENAPI_FILE = Path(__file__).resolve().parents[3] / "docs" / "openapi.json"


def openapi_text() -> str:
    """The document as stored: sorted keys, two-space indent, final newline."""
    document = create_app().openapi()
    return json.dumps(document, indent=2, sort_keys=True) + "\n"


def main() -> int:
    OPENAPI_FILE.write_text(openapi_text(), encoding="utf-8")
    print(f"wrote {OPENAPI_FILE}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
