import { render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { EvidenceOut } from "../../src/api/types";
import { CodeViewer } from "../../src/features/panel/viewers/code";
import { FactView, parseFact } from "../../src/features/panel/viewers/fact";
import { parseTree, TreeView } from "../../src/features/panel/viewers/tree";
import { EvidenceViewer } from "../../src/features/panel/viewers";

function evidence(modality: string, content: string, origin = "https://example.com/x") {
  return {
    id: "e1",
    content,
    modality,
    extraction_method: "test",
    location: { page: null, section: "cell 1" },
    bbox: null,
    span: null,
    source: {
      id: "s1",
      origin,
      publisher: "Publisher",
      source_type: "official_report",
      credibility_tier: "primary",
      credibility_rationale: null,
      published_on: null,
      snapshot_url: null,
      document_url: null,
    },
    image: null,
  } satisfies EvidenceOut;
}

describe("parseTree", () => {
  it("splits each 'path = value' line", () => {
    expect(parseTree("/a/0 = 1\n/b/@x = yes")).toEqual([
      { path: "/a/0", value: "1" },
      { path: "/b/@x", value: "yes" },
    ]);
  });

  it("gives null when a line has no separator", () => {
    expect(parseTree("/a = 1\nnot a path")).toBeNull();
  });
});

describe("parseFact", () => {
  it("reads concept, value, unit and period", () => {
    expect(
      parseFact("Revenues [us-gaap] = 383285000000 USD; from 2022-09-25 to 2023-09-30"),
    ).toEqual({
      concept: "Revenues [us-gaap]",
      value: "383285000000",
      unit: "USD",
      period: "from 2022-09-25 to 2023-09-30",
    });
  });

  it("allows a fact with no unit", () => {
    expect(parseFact("Shares = 15; as of 2023-09-30")).toEqual({
      concept: "Shares",
      value: "15",
      unit: "",
      period: "as of 2023-09-30",
    });
  });

  it("gives null for text that is not a fact", () => {
    expect(parseFact("Revenue was up")).toBeNull();
  });
});

describe("CodeViewer", () => {
  it("shows the code exactly as stored, with no invented line numbers", () => {
    const code = "def f(x):\n    return x + 1";
    const { container } = render(<CodeViewer content={code} section="cell 1" />);

    expect(container.querySelector("pre")?.textContent).toBe(code);
    expect(screen.getByText("cell 1")).toBeInTheDocument();
  });
});

describe("TreeView", () => {
  it("renders each path with its value", () => {
    render(<TreeView content={"/a/0 = 1\n/b/@x = yes"} />);
    const list = screen.getByRole("list", { name: "Structured record" });

    expect(within(list).getByText("/a/0")).toBeInTheDocument();
    expect(within(list).getByText("yes")).toBeInTheDocument();
  });

  it("shows text that is not a path list as written", () => {
    render(<TreeView content="just words" />);

    expect(screen.getByText("just words")).toBeInTheDocument();
    expect(screen.queryByRole("list")).toBeNull();
  });
});

describe("FactView", () => {
  it("shows the concept, value, unit, period and a link to the filing", () => {
    render(
      <FactView
        content="Revenues [us-gaap] = 383285000000 USD; from 2022-09-25 to 2023-09-30"
        origin="https://www.sec.gov/Archives/edgar/data/320193/x.htm"
      />,
    );

    expect(screen.getByText("Revenues [us-gaap]")).toBeInTheDocument();
    expect(screen.getByText("383285000000 USD")).toBeInTheDocument();
    expect(screen.getByText("from 2022-09-25 to 2023-09-30")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Original filing" })).toHaveAttribute(
      "href",
      "https://www.sec.gov/Archives/edgar/data/320193/x.htm",
    );
  });

  it("does not link a filing whose origin is not http or https", () => {
    render(
      <FactView content="Revenues = 1; as of 2023-09-30" origin="javascript:alert(1)" />,
    );

    expect(screen.queryByRole("link", { name: "Original filing" })).toBeNull();
  });

  it("shows text that is not a fact as written", () => {
    render(<FactView content="Revenue was up" origin="https://x.example" />);

    expect(screen.getByText("Revenue was up")).toBeInTheDocument();
  });
});

describe("EvidenceViewer routing", () => {
  it("renders a filing fact with its fact view", () => {
    render(
      <EvidenceViewer
        evidence={evidence(
          "filing_fact",
          "Shares = 15; as of 2023-09-30",
          "https://x.example/f",
        )}
      />,
    );

    expect(screen.getByText("Shares")).toBeInTheDocument();
  });
});
