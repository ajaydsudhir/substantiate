import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { AnswerText, type AnswerSentenceView } from "../../src/components/ai/AnswerText";

// Frontend plan 12.1 long answers: 5,000 words and 40 claims, each claim cited by one sentence.
const CLAIMS = 40;
const WORDS_PER_SENTENCE = 125;
const sentences: AnswerSentenceView[] = Array.from({ length: CLAIMS }, (_, index) => ({
  text:
    Array.from({ length: WORDS_PER_SENTENCE }, (__, word) => `w${index}_${word}`).join(
      " ",
    ) + ".",
  marker: {
    number: index + 1,
    claimId: `claim-${index + 1}`,
    claimText: `Claim ${index + 1}`,
    status: "supported",
    humanConfirmed: false,
  },
}));

describe("AnswerText with a long answer", () => {
  it("renders all 5,000 words and one marker for each of 40 claims", () => {
    render(
      <AnswerText sentences={sentences} activeClaimId={null} onSelectClaim={() => {}} />,
    );
    const markers = screen.getAllByRole("button", { name: /^Claim \d+, / });
    expect(markers).toHaveLength(CLAIMS);
    const words = document.body.textContent?.split(/\s+/).filter(Boolean).length ?? 0;
    expect(words).toBeGreaterThanOrEqual(CLAIMS * WORDS_PER_SENTENCE);
  });
});
