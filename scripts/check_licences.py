"""Licence policy for the locked runtime and dev dependencies.

Input is the JSON from `pip-licenses --from=mixed --format=json`, run in an
environment built from `uv export` (see the `supply-chain` recipe in the justfile).

Rules:
- A strong copyleft licence (GPL or AGPL, any version) fails the check, unless the
  package is in ACCEPTED with the ADR that accepts it.
- A missing or UNKNOWN licence fails the check until the package is in REVIEWED,
  with the licence found in its own source distribution.
- Other licences pass. LGPL and MPL are weak copyleft and pass; ADR 0014 records why.
- Strong copyleft is matched on the first line of the licence field only.

Exit status: 0 clean, 1 a rule failed, 2 the input could not be read.
"""

import json
import re
import sys
from pathlib import Path
from typing import Final

# Package name (canonical form) -> ADR number that accepts its strong copyleft licence.
ACCEPTED: Final[dict[str, str]] = {}

# Package name (canonical form) -> the licence found in its sdist, with the version.
REVIEWED: Final[dict[str, str]] = {
    "huey": "MIT, LICENSE in the 3.5.5 sdist; package metadata says UNKNOWN",
    "skops": "MIT, LICENSE in the 0.16.0 sdist; package metadata says UNKNOWN",
    "zss": "BSD-style, LICENSE in the 1.2.0 sdist; package metadata says UNKNOWN",
}

_UNKNOWN: Final = frozenset({"", "UNKNOWN"})
# Matches GPL and AGPL, and "GNU General Public License", but not LGPL.
_STRONG: Final = re.compile(
    r"\bA?GPL(?:v\d|\b)|GNU (?:AFFERO )?GENERAL PUBLIC LICENSE", re.IGNORECASE
)


def canonical(name: str) -> str:
    """Name as PyPI normalises it: lower case, with runs of - _ . as one dash."""
    return re.sub(r"[-_.]+", "-", name).lower()


def problems(rows: list[dict[str, str]]) -> list[str]:
    found: list[str] = []
    for row in rows:
        name = canonical(row["Name"])
        label = f"{row['Name']} {row['Version']}"
        licence = row["License"].strip()
        # Only the first line names the licence. Some packages paste their full
        # licence text here, and a body that mentions the GPL is not a GPL licence.
        title = licence.splitlines()[0] if licence else ""
        if _STRONG.search(title) and name not in ACCEPTED:
            found.append(f"{label}: strong copyleft licence {title!r}")
        elif licence in _UNKNOWN and name not in REVIEWED:
            found.append(f"{label}: licence unknown; review it and add it to REVIEWED")
    return found


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("usage: check_licences.py LICENCES.json", file=sys.stderr)
        return 2
    try:
        rows = json.loads(Path(argv[1]).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        print(f"cannot read {argv[1]}: {error}", file=sys.stderr)
        return 2
    failures = problems(rows)
    for failure in failures:
        print(f"FAIL {failure}")
    print(f"{len(rows)} packages checked, {len(failures)} problem(s)")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
