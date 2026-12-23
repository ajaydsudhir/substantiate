"""Pure functions that turn API records into table rows, images and summaries.

No Gradio and no HTTP here, so each rule is tested on its own.
"""

import io
from decimal import Decimal
from typing import Any

from PIL import Image

EXCERPT_CHARS = 200


def excerpt(text: str, limit: int = EXCERPT_CHARS) -> str:
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


def claim_rows(
    claims: list[dict[str, Any]], evidence: dict[str, dict[str, Any]]
) -> list[list[str]]:
    """One row per verdict: claim, verdict, excerpt, source, date, tier, page."""
    rows: list[list[str]] = []
    for claim in claims:
        for verdict in claim["relationships"] or [None]:
            if verdict is None:
                rows.append(
                    [claim["text"], claim["verification_status"], "", "", "", "", ""]
                )
                continue
            item = evidence.get(verdict["evidence_id"], {})
            source = item.get("source", {})
            location = item.get("location", {})
            rows.append(
                [
                    claim["text"],
                    f"{verdict['relationship_type']} "
                    f"({verdict['verification_status']})",
                    excerpt(item.get("content", "")),
                    source.get("origin", ""),
                    source.get("published_on") or "undated",
                    source.get("credibility_tier") or "unrated",
                    str(location.get("page") or ""),
                ]
            )
    return rows


def trace_rows(events: list[dict[str, Any]]) -> list[list[str]]:
    return [
        [str(e["sequence"]), e["stage"], str(e["cost_usd"]), _note(e["decision"])]
        for e in events
    ]


def _note(decision: dict[str, Any]) -> str:
    return ", ".join(f"{key}={value}" for key, value in decision.items())[:200]


def cost_summary(spent: str | None, cap: str | None) -> str:
    """Spent, cap and what is left, in USD. Unknown values are named, not guessed."""
    if spent is None:
        return "Cost: not recorded yet."
    if cap is None:
        return f"Spent ${Decimal(spent):.4f}. No cap is set."
    left = Decimal(cap) - Decimal(spent)
    return f"Spent ${Decimal(spent):.4f} of ${Decimal(cap):.2f}. Left ${left:.4f}."


def annotated_page(
    png: bytes, box_px: dict[str, float] | None, label: str
) -> tuple[Image.Image, list[tuple[tuple[int, int, int, int], str]]]:
    """The page image and the evidence box in whole pixels, for AnnotatedImage."""
    image = Image.open(io.BytesIO(png)).convert("RGB")
    if box_px is None:
        return image, []
    box = (
        round(box_px["x0"]),
        round(box_px["y0"]),
        round(box_px["x1"]),
        round(box_px["y1"]),
    )
    return image, [(box, label)]
