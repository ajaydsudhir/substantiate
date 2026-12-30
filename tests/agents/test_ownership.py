"""One owner per agent output (ADR 0027): each output is built in its owner module.

Ablation switches may bypass the Verifier on purpose; those sites are listed.
"""

import ast
from pathlib import Path

SRC = Path(__file__).resolve().parents[2] / "src" / "substantiate"

# Output type constructor -> the only modules allowed to call it.
OWNERS: dict[str, set[str]] = {
    "CandidateSet": {"agents/writer.py"},
    "DraftBody": {"agents/writer.py"},
    "VisualReading": {"agents/reader.py"},
    "ReadResult": {"agents/reader.py"},
    "SourceReadResult": {"agents/reader.py"},
    "RelationshipVerdict": {"verification/relationship.py"},
}

# Support set without the Verifier, only in no-verifier ablation runs.
ABLATION_ACCEPTORS = {"verification/extraction.py", "orchestration/work.py"}


def _modules(predicate) -> dict[str, set[str]]:
    """Map each name found by `predicate` on a Call node to the files calling it."""
    found: dict[str, set[str]] = {}
    for path in SRC.rglob("*.py"):
        rel = path.relative_to(SRC).as_posix()
        for node in ast.walk(ast.parse(path.read_text(), filename=rel)):
            if isinstance(node, ast.Call):
                name = predicate(node)
                if name:
                    found.setdefault(name, set()).add(rel)
    return found


def _callee(node: ast.Call) -> str | None:
    fn = node.func
    if isinstance(fn, ast.Name):
        return fn.id
    if isinstance(fn, ast.Attribute):
        return fn.attr
    return None


def _accepts_as_supported(node: ast.Call) -> str | None:
    """`EvidenceRelationship(..., verification_status=VerificationStatus.SUPPORTED)`."""
    if _callee(node) != "EvidenceRelationship":
        return None
    for kw in node.keywords:
        value = kw.value
        if (
            kw.arg == "verification_status"
            and isinstance(value, ast.Attribute)
            and value.attr == "SUPPORTED"
        ):
            return "EvidenceRelationship:SUPPORTED"
    return None


def test_each_output_type_is_built_only_by_its_owner() -> None:
    built = _modules(_callee)
    for output, owners in OWNERS.items():
        assert built.get(output, set()) <= owners, (output, built.get(output))


def test_only_ablation_paths_accept_support_without_the_verifier() -> None:
    found = _modules(_accepts_as_supported)
    accepted = found.get("EvidenceRelationship:SUPPORTED", set())
    assert accepted <= ABLATION_ACCEPTORS, accepted
