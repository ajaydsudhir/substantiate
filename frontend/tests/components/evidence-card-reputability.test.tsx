import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { AnswerClaim, CitedEvidence } from "../../src/api/types";
import { ClaimEvidenceCard } from "../../src/features/panel/ClaimEvidenceCard";

function blog(): CitedEvidence {
  return {
    evidence_id: "b",
    display: "Example Blog",
    origin: "https://blog.example.com/post",
    source_type: "blog_post",
    credibility_tier: "tertiary",
    credibility_rationale: "opinion or summary, author unverified",
    published_on: "2025-01-02",
    relationship_type: "supports",
    verification_status: "supported",
    excerpt: "The house has 4 rooms.",
    explanation: "",
  };
}

describe("ClaimEvidenceCard reputability", () => {
  it("shows the tier label, the date and the reason on the card", () => {
    const claim = {
      id: "c1",
      text: "The house has 4 rooms.",
      verification_status: "supported",
      evidence: [blog()],
    } as AnswerClaim;

    render(<ClaimEvidenceCard claim={claim} onOpenEvidence={() => {}} />);

    expect(screen.getByText(/Example Blog/)).toBeInTheDocument();
    expect(screen.getByText(/2025-01-02/)).toBeInTheDocument();
    expect(screen.getByText("opinion or summary, author unverified")).toBeInTheDocument();
  });
});
