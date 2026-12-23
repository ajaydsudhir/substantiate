import json
from pathlib import Path

from substantiate.domain.enums import RelationshipType
from substantiate.evaluation import musciclaims


def row(claim_id: str, label: str) -> dict[str, str]:
    return {
        "claim_id": claim_id,
        "claim_text": f"claim {claim_id}",
        "label_3class": label,
        "associated_figure_filepath": f"paper_figures/{claim_id}.jpg",
        "domain": "biology",
    }


def test_support_and_contradict_map_and_neutral_is_skipped(tmp_path: Path) -> None:
    rows = [row("a", "SUPPORT"), row("b", "NEUTRAL"), row("c", "CONTRADICT")]
    (tmp_path / musciclaims.FILE).write_text(
        "\n".join(json.dumps(r) for r in rows) + "\n"
    )

    supported, contradicted = list(musciclaims.pairs(tmp_path))

    assert supported.gold is RelationshipType.SUPPORTS
    assert contradicted.gold is RelationshipType.CONTRADICTS
    assert contradicted.lossy is True
    assert supported.evidence_kind == "figure"
    assert supported.evidence_text is None  # image-only
    assert supported.evidence_ref == "paper_figures/a.jpg"
