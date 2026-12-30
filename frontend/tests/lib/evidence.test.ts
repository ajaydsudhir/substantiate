import { describe, expect, it } from "vitest";
import type { AnswerClaim, CitedEvidence } from "../../src/api/types";
import { conflictOf, relationCounts } from "../../src/lib/evidence";
import { safeHref } from "../../src/lib/safe-link";
import { citedSourceText } from "../../src/lib/citation";

function cited(id: string, relationship_type: string): CitedEvidence {
  return {
    evidence_id: id,
    display: `Source ${id}`,
    origin: "https://example.org/paper",
    source_type: "preprint",
    credibility_tier: "primary",
    credibility_rationale: null,
    published_on: "2020-01-02T00:00:00Z",
    relationship_type,
    verification_status: "supported",
    excerpt: "text",
    explanation: "",
  };
}

function claim(evidence: CitedEvidence[]): AnswerClaim {
  return {
    id: "c1",
    text: "A claim",
    verification_status: "supported",
    evidence,
  } as AnswerClaim;
}

describe("relationCounts", () => {
  it("counts each relation type and ignores unknown ones", () => {
    const counts = relationCounts([
      cited("a", "supports"),
      cited("b", "supports"),
      cited("c", "partially_supports"),
      cited("d", "contradicts"),
      cited("e", "insufficient_information"),
      cited("f", "something_new"),
    ]);
    expect(counts).toEqual({
      supporting: 2,
      partial: 1,
      contradicting: 1,
      insufficient: 1,
    });
  });
});

describe("conflictOf", () => {
  it("is a conflict when one passage contradicts and another supports", () => {
    const conflict = conflictOf(claim([cited("a", "supports"), cited("d", "contradicts")]));
    expect(conflict?.supporting.map((item) => item.evidence_id)).toEqual(["a"]);
    expect(conflict?.contradicting.map((item) => item.evidence_id)).toEqual(["d"]);
  });

  it("is not a conflict when nothing contradicts", () => {
    expect(conflictOf(claim([cited("a", "supports")]))).toBeNull();
  });

  it("is not a conflict when nothing supports", () => {
    expect(conflictOf(claim([cited("d", "contradicts")]))).toBeNull();
  });
});

describe("safeHref", () => {
  it("allows http and https origins", () => {
    expect(safeHref("https://example.org/a")).toBe("https://example.org/a");
    expect(safeHref("http://example.org/a")).toBe("http://example.org/a");
  });

  it("rejects script, data and non-URL origins", () => {
    expect(safeHref("javascript:alert(1)")).toBeNull();
    expect(safeHref("data:text/html,hi")).toBeNull();
    expect(safeHref("arxiv:2001.00001")).toBeNull();
    expect(safeHref("not a url")).toBeNull();
  });
});

describe("citedSourceText", () => {
  it("builds a plain citation with the date and origin", () => {
    expect(citedSourceText(cited("a", "supports"))).toBe(
      "Source a (2020-01-02). https://example.org/paper",
    );
  });
});
