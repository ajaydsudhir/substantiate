import { describe, expect, it } from "vitest";
import type { AnswerClaim, InvestigationDetail } from "../../src/api/types";
import { buildSentenceViews } from "../../src/lib/answer-view";
import { answerCopyText } from "../../src/lib/copy-text";
import { deriveSources } from "../../src/lib/sources";

const claim = (id: string, text: string, status = "supported"): AnswerClaim => ({
  id,
  text,
  verification_status: status,
  human_confirmed: false,
  evidence: [
    {
      evidence_id: `e-${id}`,
      display: id === "b" ? "arXiv" : "Paper A",
      origin: id === "b" ? "https://arxiv.org/abs/2" : "https://example.org/a",
      source_type: "preprint",
      credibility_tier: "secondary",
      credibility_rationale: null,
      published_on: null,
      relationship_type: "supports",
      verification_status: "supported",
      excerpt: `Passage for ${id}`,
      explanation: "",
    },
  ],
});

const detail: InvestigationDetail = {
  id: "i1",
  session_id: "s1",
  query: "q",
  status: "answered",
  stage: null,
  answer: null,
  answer_status: "limited",
  answer_confidence: "medium",
  sentences: [
    { claim_id: "b", text: "Second claim first." },
    { claim_id: "a", text: "First claim second." },
    { claim_id: "b", text: "Again the second." },
    { claim_id: "missing", text: "A sentence with no known claim." },
  ],
  claims: [claim("a", "Claim A"), claim("b", "Claim B", "contradicted")],
  gaps: [],
  steps: 3,
  spent_usd: "0.03",
  cost_cap_usd: "0.50",
  failure: null,
  created_at: "2026-01-01T00:00:00Z",
  options: {},
  finished_at: null,
  supported_claims: 0,
  total_claims: 0,
  activity: [],
};

describe("buildSentenceViews", () => {
  it("numbers claims in the order they first appear", () => {
    const views = buildSentenceViews(detail);
    expect(views[0]?.marker?.number).toBe(1);
    expect(views[1]?.marker?.number).toBe(2);
    expect(views[2]?.marker?.number).toBe(1);
  });

  it("gives a sentence with no known claim no marker", () => {
    expect(buildSentenceViews(detail)[3]?.marker).toBeNull();
  });

  it("carries the claim's status for the marker", () => {
    expect(buildSentenceViews(detail)[0]?.marker?.status).toBe("contradicted");
  });
});

describe("answerCopyText", () => {
  it("writes numbered sentences and a source list as plain text", () => {
    const text = answerCopyText(detail);
    expect(text).toContain("Second claim first. [1] First claim second. [2]");
    expect(text).toContain("Sources:\n- Paper A\n- arXiv");
    expect(text).not.toMatch(/<[a-z]/i);
  });
});

describe("deriveSources", () => {
  it("lists each origin once and counts the claims that cite it", () => {
    const sources = deriveSources(detail.claims);
    expect(sources.map((source) => [source.display, source.claimCount])).toEqual([
      ["Paper A", 1],
      ["arXiv", 1],
    ]);
  });
});
