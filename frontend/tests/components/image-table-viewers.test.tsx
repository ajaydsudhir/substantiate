import { render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { boxPercent } from "../../src/features/panel/viewers/image";
import { parseGrid } from "../../src/features/panel/viewers/grid";
import { TableViewer } from "../../src/features/panel/viewers/table";

describe("parseGrid", () => {
  it("splits rows on newlines and cells on ' | '", () => {
    expect(parseGrid("Model | Score\nAlpha | 0.71")).toEqual([
      ["Model", "Score"],
      ["Alpha", "0.71"],
    ]);
  });

  it("gives null when rows have different cell counts", () => {
    expect(parseGrid("a | b\nc")).toBeNull();
  });

  it("gives null when there is no cell separator", () => {
    expect(parseGrid("Revenue rose 12 percent.")).toBeNull();
  });

  it("gives null for empty content", () => {
    expect(parseGrid("   ")).toBeNull();
  });
});

describe("boxPercent", () => {
  it("places a pixel box as percentages of the natural image size", () => {
    expect(
      boxPercent({ x0: 10, y0: 20, x1: 110, y1: 70 }, { width: 200, height: 100 }),
    ).toEqual({ left: 5, top: 20, width: 50, height: 50 });
  });

  it("clamps a box that runs past the image edge", () => {
    expect(
      boxPercent({ x0: 150, y0: 0, x1: 260, y1: 100 }, { width: 200, height: 100 }),
    ).toEqual({ left: 75, top: 0, width: 25, height: 100 });
  });

  it("is null when the image size is not known yet", () => {
    expect(boxPercent({ x0: 1, y0: 1, x1: 2, y1: 2 }, { width: 0, height: 0 })).toBeNull();
  });
});

describe("TableViewer", () => {
  it("renders the first row as headers and the rest as cells", () => {
    render(<TableViewer content={"Model | Score\nAlpha | 0.71"} />);
    const table = screen.getByRole("table");

    expect(
      within(table)
        .getAllByRole("columnheader")
        .map((c) => c.textContent),
    ).toEqual(["Model", "Score"]);
    expect(within(table).getByRole("cell", { name: "0.71" })).toBeInTheDocument();
  });

  it("shows ragged content as text, not as a broken table", () => {
    render(<TableViewer content={"a | b\nc"} />);

    expect(screen.queryByRole("table")).toBeNull();
    expect(screen.getByText(/a \| b/)).toBeInTheDocument();
  });
});
