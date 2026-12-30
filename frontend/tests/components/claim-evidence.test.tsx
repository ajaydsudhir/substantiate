import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import type { AnswerClaim, CitedEvidence } from "../../src/api/types";
import { ClaimEvidenceCard } from "../../src/features/panel/ClaimEvidenceCard";

function cited(id: string, relationship_type: string, origin: string): CitedEvidence {
  return {
    evidence_id: id,
    display: `Source ${id}`,
    origin,
    source_type: "preprint",
    credibility_tier: "primary",
    credibility_rationale: null,
    published_on: null,
    relationship_type,
    verification_status: "supported",
    excerpt: `Excerpt ${id}`,
    explanation: "",
  };
}

const claim: AnswerClaim = {
  id: "c1",
  text: "Scaling is compute optimal",
  verification_status: "supported",
  evidence: [
    cited("a", "supports", "https://example.org/a"),
    cited("d", "contradicts", "javascript:alert(1)"),
  ],
} as AnswerClaim;

describe("ClaimEvidenceCard", () => {
  it("shows relation counts and the conflict with both sides", () => {
    render(<ClaimEvidenceCard claim={claim} onOpenEvidence={() => {}} />);
    expect(
      screen.getByText(/1 supporting · 0 partial · 1 contradicting/),
    ).toBeInTheDocument();
    expect(screen.getByRole("region", { name: "Conflicting sources" })).toBeInTheDocument();
    expect(screen.getByText("Supports the claim")).toBeInTheDocument();
    expect(screen.getByText("Contradicts the claim")).toBeInTheDocument();
  });

  it("links only http and https origins", () => {
    render(<ClaimEvidenceCard claim={claim} onOpenEvidence={() => {}} />);
    const links = screen.getAllByRole("link", { name: "Original source" });
    expect(links).toHaveLength(1);
    expect(links[0]).toHaveAttribute("href", "https://example.org/a");
    expect(links[0]).toHaveAttribute("rel", "noopener noreferrer");
  });

  it("opens a passage by its evidence id", async () => {
    const onOpen = vi.fn();
    render(<ClaimEvidenceCard claim={claim} onOpenEvidence={onOpen} />);
    const passage = screen.getByText("Excerpt a").closest("li") as HTMLElement;
    await userEvent
      .setup()
      .click(within(passage).getByRole("button", { name: "Open passage from Source a" }));
    expect(onOpen).toHaveBeenCalledWith("a");
  });

  it("never describes a passage as verified", () => {
    const { container } = render(
      <ClaimEvidenceCard claim={claim} onOpenEvidence={() => {}} />,
    );
    expect(container.textContent?.toLowerCase()).not.toContain("verified");
  });
});
