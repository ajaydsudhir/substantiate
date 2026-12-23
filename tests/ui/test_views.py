import io

from PIL import Image

from substantiate.ui.views import (
    annotated_page,
    claim_rows,
    cost_summary,
    excerpt,
    trace_rows,
)


def _png(width: int, height: int) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (width, height), "white").save(buffer, format="PNG")
    return buffer.getvalue()


def test_excerpt_collapses_space_and_cuts_long_text() -> None:
    assert excerpt("a  b\n c") == "a b c"
    cut = excerpt("x" * 500, limit=20)
    assert len(cut) == 20 and cut.endswith("…")


def test_claim_rows_show_verdict_source_date_tier_and_page() -> None:
    claims = [
        {
            "text": "Tool X supports JSON.",
            "verification_status": "supported",
            "relationships": [
                {
                    "evidence_id": "e1",
                    "relationship_type": "supports",
                    "verification_status": "supported",
                }
            ],
        },
        {
            "text": "Unchecked claim.",
            "verification_status": "pending",
            "relationships": [],
        },
    ]
    evidence = {
        "e1": {
            "content": "Tool X returns JSON.",
            "location": {"page": 3},
            "source": {
                "origin": "doi:10.1/x",
                "published_on": "2025-03-01",
                "credibility_tier": "primary",
            },
        }
    }

    rows = claim_rows(claims, evidence)

    assert rows[0] == [
        "Tool X supports JSON.",
        "supports (supported)",
        "Tool X returns JSON.",
        "doi:10.1/x",
        "2025-03-01",
        "primary",
        "3",
    ]
    assert rows[1][1] == "pending"


def test_trace_rows_are_in_sequence_with_notes() -> None:
    rows = trace_rows(
        [
            {
                "sequence": 0,
                "stage": "plan",
                "cost_usd": "0.0100",
                "decision": {"claims": 2},
            }
        ]
    )
    assert rows == [["0", "plan", "0.0100", "claims=2"]]


def test_cost_summary_states_left_and_handles_unknown() -> None:
    assert cost_summary("0.02", "0.50") == "Spent $0.0200 of $0.50. Left $0.4800."
    assert cost_summary(None, None) == "Cost: not recorded yet."
    assert cost_summary("0.02", None) == "Spent $0.0200. No cap is set."


def test_box_maps_to_whole_pixels_for_annotated_image() -> None:
    image, annotations = annotated_page(
        _png(200, 300), {"x0": 15.2, "y0": 30.0, "x1": 165.0, "y1": 60.6}, "evidence"
    )

    assert image.size == (200, 300)
    assert annotations == [((15, 30, 165, 61), "evidence")]


def test_crop_without_box_has_no_annotation() -> None:
    _, annotations = annotated_page(_png(10, 10), None, "evidence")
    assert annotations == []
