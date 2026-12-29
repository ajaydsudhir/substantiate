import { describe, expect, it } from "vitest";
import type { CandidateOut, ReviewOut } from "../../src/api/types";
import { decisionActions, MAX_ACTIONS } from "../../src/lib/review-actions";

function candidate(id: string): CandidateOut {
  return {
    evidence_id: id,
    relationship_type: "supports",
    verification_status: "supported",
    explanation: "",
    origin: "https://example.org",
    excerpt: "text",
  };
}

const review = {
  key: "k",
  reason: "conflict",
  claim_id: "claim-1",
  claim_text: "A claim",
  candidates: [candidate("e1"), candidate("e2")],
  claims: [],
} as ReviewOut;

describe("decisionActions", () => {
  it("sends a select or drop for each chosen candidate, with the claim id", () => {
    expect(decisionActions(review, { e1: "select", e2: "drop" }, null)).toEqual([
      { type: "select", claim_id: "claim-1", evidence_id: "e1" },
      { type: "drop", claim_id: "claim-1", evidence_id: "e2" },
    ]);
  });

  it("sends nothing when no candidate is chosen", () => {
    expect(decisionActions(review, {}, null)).toEqual([]);
  });

  it("never adds evidence the system did not find", () => {
    const actions = decisionActions(review, { "not-a-candidate": "select" }, null);
    expect(actions).toEqual([]);
  });

  it("sends confirm alone, without candidate choices", () => {
    expect(decisionActions(review, { e1: "select" }, { type: "confirm" })).toEqual([
      { type: "confirm", claim_id: "claim-1" },
    ]);
  });

  it("sends search with a trimmed hint, or null when the hint is blank", () => {
    expect(decisionActions(review, {}, { type: "search", hint: "  2024 study  " })).toEqual(
      [{ type: "search", claim_id: "claim-1", hint: "2024 study" }],
    );
    expect(decisionActions(review, {}, { type: "search", hint: "  " })).toEqual([
      { type: "search", claim_id: "claim-1", hint: null },
    ]);
  });

  it("sends nothing when the review names no claim", () => {
    expect(decisionActions({ ...review, claim_id: null }, { e1: "select" }, null)).toEqual(
      [],
    );
  });

  it("the API limit is ten actions", () => {
    expect(MAX_ACTIONS).toBe(10);
  });
});
