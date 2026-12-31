import { render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { apiFetchBlob } from "../../src/api/client";
import { fitScale, PdfPassage, pdfHighlight } from "../../src/features/panel/viewers/pdf";

const pdfMock = vi.hoisted(() => ({
  getDocument: vi.fn(),
}));

vi.mock("../../src/api/client", () => ({
  apiFetchBlob: vi.fn(),
}));

vi.mock("pdfjs-dist", () => ({
  GlobalWorkerOptions: { workerSrc: "" },
  getDocument: pdfMock.getDocument,
}));

const BOX = { x0: 72, y0: 100, x1: 272, y1: 120 };

describe("pdfHighlight", () => {
  it("scales a page box from PDF points to CSS pixels", () => {
    const box = pdfHighlight({ kind: "page_bbox", page: 2, bbox: BOX }, 2, 2);

    expect(box).toEqual({ left: 144, top: 200, width: 400, height: 40 });
  });

  it("draws nothing for another page, another span kind, or no span", () => {
    expect(pdfHighlight({ kind: "page_bbox", page: 3, bbox: BOX }, 2, 1)).toBeNull();
    expect(pdfHighlight({ kind: "cells", ref: "A1" }, 2, 1)).toBeNull();
    expect(pdfHighlight(null, 2, 1)).toBeNull();
  });
});

describe("fitScale", () => {
  it("fits the column and never enlarges past 2x", () => {
    expect(fitScale(612, 640)).toBeCloseTo(640 / 612);
    expect(fitScale(100, 640)).toBe(2);
  });
});

describe("PdfPassage", () => {
  it("shows the page with the passage box over it", async () => {
    vi.mocked(apiFetchBlob).mockResolvedValue(new Blob([new Uint8Array([1, 2])]));
    const render = vi.fn(() => ({ promise: Promise.resolve() }));
    pdfMock.getDocument.mockReturnValue({
      promise: Promise.resolve({
        getPage: async () => ({
          getViewport: ({ scale }: { scale: number }) => ({
            width: 612 * scale,
            height: 792 * scale,
          }),
          render,
        }),
        destroy: vi.fn(),
      }),
      destroy: vi.fn(),
    });

    renderPassage();

    await waitFor(() => expect(screen.getByTestId("pdf-highlight")).toBeTruthy());
    expect(apiFetchBlob).toHaveBeenCalledWith("/v1/uploads/abc/document", "s1");
    expect(render).toHaveBeenCalled();
  });

  it("says the page could not be shown when the document cannot be read", async () => {
    vi.mocked(apiFetchBlob).mockRejectedValue(new Error("gone"));

    renderPassage();

    expect(await screen.findByText("This page could not be shown.")).toBeTruthy();
  });
});

function renderPassage() {
  return render(
    <PdfPassage
      documentUrl="/v1/uploads/abc/document"
      sessionId="s1"
      page={2}
      span={{ kind: "page_bbox", page: 2, bbox: BOX }}
    />,
  );
}
