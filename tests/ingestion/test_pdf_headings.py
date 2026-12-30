"""Section headings: number-only and running-header headings are not sections."""

import pytest

pytest.importorskip("docling", reason="needs the ml dependency group")

from docling_core.types.doc import (  # noqa: E402
    BoundingBox,
    CoordOrigin,
    DocItemLabel,
    DoclingDocument,
    ProvenanceItem,
    Size,
)

from substantiate.ingestion.parsers.pdf import text_elements  # noqa: E402


def _prov(page: int, top: float, text: str) -> ProvenanceItem:
    return ProvenanceItem(
        page_no=page,
        bbox=BoundingBox(
            l=72, t=top, r=300, b=top + 14, coord_origin=CoordOrigin.TOPLEFT
        ),
        charspan=(0, len(text)),
    )


def _document() -> DoclingDocument:
    doc = DoclingDocument(name="headings")
    doc.add_page(page_no=1, size=Size(width=612, height=792))
    doc.add_page(page_no=2, size=Size(width=612, height=792))
    doc.add_heading("Letterhead Co", prov=_prov(1, 20, "Letterhead Co"))
    doc.add_heading("Letterhead Co", prov=_prov(2, 20, "Letterhead Co"))
    doc.add_heading("Results", prov=_prov(1, 200, "Results"))
    doc.add_heading("2009", prov=_prov(1, 300, "2009"))
    doc.add_text(
        label=DocItemLabel.TEXT,
        text="Body after the year cell.",
        prov=_prov(1, 330, "Body after the year cell."),
    )
    doc.add_heading("Business segments", prov=_prov(1, 400, "Business segments"))
    doc.add_heading("Business segments", prov=_prov(2, 400, "Business segments"))
    doc.add_text(
        label=DocItemLabel.TEXT,
        text="Second page body.",
        prov=_prov(2, 430, "Second page body."),
    )
    return doc


def test_number_only_and_running_headers_are_not_sections() -> None:
    elements = {e.text: e for e in text_elements(_document())}

    assert elements["Body after the year cell."].section == "Results"
    assert elements["Second page body."].section == "Business segments"


def test_running_header_never_becomes_a_section() -> None:
    sections = {e.section for e in text_elements(_document())}

    assert "Letterhead Co" not in sections
    assert "2009" not in sections
