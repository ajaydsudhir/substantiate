import { describe, expect, it } from "vitest";
import type { CitedEvidence, InvestigationDetail } from "../../src/api/types";
import { deriveKnowledge, filterKnowledge } from "../../src/lib/knowledge";

function cited(evidenceId: string, origin: string, display: string): CitedEvidence {
  return {
    evidence_id: evidenceId,
    display,
    origin,
    source_type: "preprint",
    credibility_tier: "primary",
    credibility_rationale: null,
    published_on: null,
    relationship_type: "supports",
    verification_status: "supported",
    excerpt: `excerpt ${evidenceId}`,
    explanation: "",
  };
}

function detail(claims: { id: string; text: string; evidence: CitedEvidence[] }[]) {
  return {
    claims: claims.map((c) => ({ ...c, verification_status: "supported" })),
  } as unknown as InvestigationDetail;
}

describe("deriveKnowledge", () => {
  const first = detail([
    {
      id: "c1",
      text: "First claim",
      evidence: [cited("e1", "https://a.org", "A"), cited("e2", "https://b.org", "B")],
    },
  ]);
  const second = detail([
    { id: "c2", text: "Second claim", evidence: [cited("e1", "https://a.org", "A")] },
  ]);

  it("lists each source once, with its claim count", () => {
    const sources = deriveKnowledge([first, second]);
    expect(sources.map((s) => s.origin)).toEqual(["https://a.org", "https://b.org"]);
    expect(sources[0]?.claimCount).toBe(2);
    expect(sources[1]?.claimCount).toBe(1);
  });

  it("lists each passage once and keeps every claim that cites it", () => {
    const [sourceA] = deriveKnowledge([first, second]);
    expect(sourceA?.items).toHaveLength(1);
    expect(sourceA?.items[0]?.claims).toEqual(["First claim", "Second claim"]);
  });

  it("is empty for a session with no cited passages", () => {
    expect(deriveKnowledge([detail([])])).toEqual([]);
  });
});

describe("filterKnowledge", () => {
  const sources = deriveKnowledge([
    detail([
      {
        id: "c1",
        text: "x",
        evidence: [cited("e1", "https://arxiv.org/abs/1", "Kaplan et al")],
      },
    ]),
  ]);

  it("matches publisher or origin, ignoring case", () => {
    expect(filterKnowledge(sources, "KAPLAN")).toHaveLength(1);
    expect(filterKnowledge(sources, "arxiv")).toHaveLength(1);
    expect(filterKnowledge(sources, "nomatch")).toHaveLength(0);
  });

  it("returns everything for an empty query", () => {
    expect(filterKnowledge(sources, "   ")).toHaveLength(1);
  });
});
