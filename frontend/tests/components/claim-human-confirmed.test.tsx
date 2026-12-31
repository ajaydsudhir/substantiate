import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { AnswerClaim } from "../../src/api/types";
import { ClaimMarker } from "../../src/components/ai/ClaimMarker";
import { ClaimEvidenceCard } from "../../src/features/panel/ClaimEvidenceCard";

function claim(overrides: Partial<AnswerClaim>): AnswerClaim {
  return {
    id: "c1",
    text: "Tool X supports JSON output.",
    verification_status: "pending",
    human_confirmed: false,
    evidence: [],
    ...overrides,
  };
}

describe("a claim a person confirmed", () => {
  it("is labelled Human confirmed, with no verification badge", () => {
    render(
      <ClaimEvidenceCard
        claim={claim({ human_confirmed: true })}
        onOpenEvidence={() => {}}
      />,
    );

    expect(screen.getByText("Human confirmed")).toBeInTheDocument();
    expect(screen.queryByText("Unverified")).not.toBeInTheDocument();
  });

  it("keeps the system's status label for a claim nobody confirmed", () => {
    render(<ClaimEvidenceCard claim={claim({})} onOpenEvidence={() => {}} />);

    expect(screen.getByText("Unverified")).toBeInTheDocument();
    expect(screen.queryByText("Human confirmed")).not.toBeInTheDocument();
  });

  it("is named as confirmed by its answer marker", () => {
    render(
      <ClaimMarker
        number={1}
        claimText="Tool X supports JSON output."
        status="pending"
        humanConfirmed
        active={false}
        onSelect={() => {}}
      />,
    );

    expect(
      screen.getByRole("button", { name: /Claim 1, Human confirmed/ }),
    ).toBeInTheDocument();
  });
});
