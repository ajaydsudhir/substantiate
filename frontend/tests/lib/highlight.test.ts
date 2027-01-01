import { describe, expect, it } from "vitest";
import { highlightSegments, queryTerms } from "../../src/lib/highlight";

describe("queryTerms", () => {
  it("keeps content words longer than two characters, without stop words", () => {
    expect(queryTerms("What is the one-time home office stipend?")).toEqual([
      "one",
      "time",
      "home",
      "office",
      "stipend",
    ]);
  });

  it("keeps numbers with a decimal point whole", () => {
    expect(queryTerms("Is uptime 99.95 percent?")).toContain("99.95");
  });
});

describe("highlightSegments", () => {
  it("marks query words case-insensitively and keeps the rest plain", () => {
    const segments = highlightSegments(
      "The Home Office stipend is USD 600.",
      "home office stipend",
    );
    expect(segments.filter((s) => s.hit).map((s) => s.text)).toEqual([
      "Home",
      "Office",
      "stipend",
    ]);
    expect(segments.map((s) => s.text).join("")).toBe(
      "The Home Office stipend is USD 600.",
    );
  });

  it("returns the whole text unmarked when the query has no content words", () => {
    expect(highlightSegments("Some text", "what is it")).toEqual([
      { text: "Some text", hit: false },
    ]);
  });

  it("escapes regular-expression characters in query words", () => {
    const segments = highlightSegments("uptime (99.95) met", "99.95 (");
    expect(segments.filter((s) => s.hit).map((s) => s.text)).toEqual(["99.95"]);
  });
});
