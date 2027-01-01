import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { EvidenceOut } from "../../src/api/types";
import { EvidenceViewer, viewerKind } from "../../src/features/panel/viewers";

function evidence(modality: string): EvidenceOut {
  return {
    id: "e1",
    content: "Revenue rose 12 percent in 2024.",
    modality,
    extraction_method: "test",
    location: { page: 3, section: "Results" },
    bbox: null,
    span: null,
    source: {
      id: "s1",
      origin: "https://example.com/report",
      publisher: "Example Report",
      source_type: "official_report",
      credibility_tier: "primary",
      credibility_rationale: null,
      published_on: null,
      snapshot_url: null,
      document_url: null,
    },
    image: null,
  };
}

describe("viewerKind", () => {
  it.each([
    ["text", "passage"],
    ["email", "passage"],
    ["figure", "page"],
    ["chart", "page"],
    ["diagram", "page"],
    ["image", "page"],
    ["table", "table"],
    ["spreadsheet_range", "table"],
    ["code", "code"],
    ["structured_record", "tree"],
    ["filing_fact", "fact"],
    ["health_record", "tree"],
    ["transcript", "transcript"],
  ])("sends %s to the %s viewer", (modality, kind) => {
    expect(viewerKind(modality)).toBe(kind);
  });

  it("falls back to the passage viewer for an unknown modality", () => {
    expect(viewerKind("hologram")).toBe("passage");
  });
});

describe("EvidenceViewer", () => {
  it("shows the stored passage text for a kind without its own renderer yet", () => {
    render(<EvidenceViewer evidence={evidence("table")} />);

    expect(screen.getByText("Revenue rose 12 percent in 2024.")).toBeInTheDocument();
  });

  it("shows the passage text as text, not as markup", () => {
    const markup = { ...evidence("text"), content: "<b>bold</b> claim" };
    const { container } = render(<EvidenceViewer evidence={markup} />);

    expect(screen.getByText("<b>bold</b> claim")).toBeInTheDocument();
    expect(container.querySelector("b")).toBeNull();
  });
});

describe("EvidenceViewer query marks", () => {
  it("marks the question's words in the passage text", () => {
    const { container } = render(
      <EvidenceViewer evidence={evidence("text")} query="How much revenue rose?" />,
    );

    const marks = [...container.querySelectorAll("mark")].map((node) => node.textContent);
    expect(marks).toEqual(["Revenue", "rose"]);
  });
});

describe("uploaded PDF evidence", () => {
  function pdfEvidence(): EvidenceOut {
    const base = evidence("text");
    return {
      ...base,
      source: { ...base.source, document_url: "/v1/uploads/abc/document" },
    };
  }

  it("shows the PDF page, not the extracted passage text", () => {
    render(<EvidenceViewer evidence={pdfEvidence()} sessionId="s1" />);
    expect(screen.getByLabelText("Page 3 of the uploaded document")).toBeInTheDocument();
    expect(screen.queryByText("Revenue rose 12 percent in 2024.")).toBeNull();
  });
});
