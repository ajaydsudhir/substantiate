import { describe, expect, it } from "vitest";
import { durationText, optionLabels, supportedText } from "../../src/lib/run-summary";
import { claimCopyText } from "../../src/lib/copy-text";

describe("optionLabels", () => {
  it("shows only the switches that are on", () => {
    expect(
      optionLabels({ source: "all", review: false, low_cost: true, mode: "normal" }),
    ).toEqual(["Low cost"]);
  });

  it("shows the GitHub scope when it is not all sources", () => {
    expect(optionLabels({ source: "github" })).toEqual(["GitHub only"]);
  });

  it("shows fast mode as its own chip", () => {
    expect(optionLabels({ mode: "fast" })).toEqual(["Fast mode · 5 min"]);
  });

  it("is empty for a plain question", () => {
    expect(optionLabels({})).toEqual([]);
  });
});

describe("durationText", () => {
  const start = "2027-01-01T10:00:00Z";
  it("shows seconds under a minute", () => {
    expect(durationText(start, "2027-01-01T10:00:42Z")).toBe("Took 42 s");
  });
  it("shows minutes and seconds", () => {
    expect(durationText(start, "2027-01-01T10:05:03Z")).toBe("Took 5 min 3 s");
  });
  it("is null while the run has not ended", () => {
    expect(durationText(start, null)).toBeNull();
  });
});

describe("supportedText", () => {
  it("gives the share of supported claims", () => {
    expect(supportedText(3, 4)).toBe("3 of 4 claims supported (75%)");
  });
  it("is null when there are no claims", () => {
    expect(supportedText(0, 0)).toBeNull();
  });
});

describe("claimCopyText", () => {
  it("copies the claim with its distinct sources as plain text", () => {
    const text = claimCopyText({
      id: "c1",
      text: "Margin rose.",
      verification_status: "supported",
      human_confirmed: false,
      evidence: [
        { display: "10-K 2025, p. 4" } as never,
        { display: "10-K 2025, p. 4" } as never,
      ],
    } as never);
    expect(text).toBe("Margin rose.\n\nSources:\n- 10-K 2025, p. 4");
  });
});
