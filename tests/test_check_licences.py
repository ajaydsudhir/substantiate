"""Licence policy: copyleft and unknown licences fail, and their exceptions."""

import importlib.util
import json
from pathlib import Path
from types import ModuleType

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "check_licences.py"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("check_licences", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


check = _load()


def _row(name: str, licence: str) -> dict[str, str]:
    return {"Name": name, "Version": "1.0", "License": licence}


@pytest.mark.parametrize(
    "licence",
    [
        "MIT License",
        "BSD License",
        "Apache Software License; Apache-2.0",
        "MPL-2.0 AND (Apache-2.0 OR MIT)",
        "LGPL-3.0-only",
        "GNU Lesser General Public License v3 (LGPLv3)",
        "PSF-2.0; Python Software Foundation License",
    ],
)
def test_permissive_and_weak_copyleft_licences_pass(licence: str) -> None:
    assert check.problems([_row("pkg", licence)]) == []


@pytest.mark.parametrize(
    "licence",
    [
        "GPL-3.0-only",
        "GPL-2.0-or-later",
        "AGPL-3.0-only",
        "GPLv3",
        "GNU General Public License v3 (GPLv3)",
        "GNU Affero General Public License v3",
    ],
)
def test_strong_copyleft_licences_fail(licence: str) -> None:
    found = check.problems([_row("pkg", licence)])
    assert len(found) == 1
    assert "strong copyleft" in found[0]


@pytest.mark.parametrize("licence", ["UNKNOWN", ""])
def test_unknown_licence_fails_until_reviewed(licence: str) -> None:
    assert len(check.problems([_row("mystery", licence)])) == 1


def test_reviewed_unknown_licence_passes() -> None:
    assert check.problems([_row("huey", "UNKNOWN")]) == []


def test_reviewed_name_matches_across_spellings() -> None:
    assert check.problems([_row("Huey", "UNKNOWN")]) == []


def test_gpl_mentioned_inside_licence_text_is_not_a_gpl_licence() -> None:
    text = "License agreement for a library\n\nIt may be used with GPL code."
    assert check.problems([_row("lib", text)]) == []


def test_accepted_strong_copyleft_passes(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(check, "ACCEPTED", {"some-gpl-tool": "0099"})
    assert check.problems([_row("Some_GPL_Tool", "GPL-3.0-only")]) == []


def test_main_exit_codes(tmp_path: Path) -> None:
    clean = tmp_path / "clean.json"
    clean.write_text(json.dumps([_row("ok", "MIT License")]), encoding="utf-8")
    copyleft = tmp_path / "copyleft.json"
    copyleft.write_text(json.dumps([_row("bad", "AGPL-3.0-only")]), encoding="utf-8")
    broken = tmp_path / "broken.json"
    broken.write_text("not json", encoding="utf-8")

    assert check.main(["check_licences.py", str(clean)]) == 0
    assert check.main(["check_licences.py", str(copyleft)]) == 1
    assert check.main(["check_licences.py", str(broken)]) == 2
    assert check.main(["check_licences.py"]) == 2
