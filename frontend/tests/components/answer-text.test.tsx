import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { AnswerText } from "../../src/components/ai/AnswerText";

const XSS = 'Table 2 reports 41.5 percent <img src=x onerror="window.__xss=1">.';

describe("AnswerText", () => {
  it("shows model text as text: markup is never turned into an element", () => {
    const { container } = render(
      <AnswerText
        sentences={[{ text: XSS, marker: null }]}
        activeClaimId={null}
        onSelectClaim={() => undefined}
      />,
    );
    expect(screen.getByText(XSS)).toBeInTheDocument();
    expect(container.querySelector("img")).toBeNull();
  });

  it("opens the claim when its marker is selected", async () => {
    const user = userEvent.setup();
    const onSelectClaim = vi.fn();
    render(
      <AnswerText
        sentences={[
          {
            text: "The model answers in JSON.",
            marker: {
              number: 1,
              claimId: "c1",
              claimText: "JSON output",
              status: "supported",
              humanConfirmed: false,
            },
          },
        ]}
        activeClaimId={null}
        onSelectClaim={onSelectClaim}
      />,
    );
    await user.tab();
    expect(
      screen.getByRole("button", { name: "Claim 1, Supported: JSON output" }),
    ).toHaveFocus();
    await user.keyboard("{Enter}");
    expect(onSelectClaim).toHaveBeenCalledWith("c1");
  });

  it("names a contradicted claim in words, not only by colour", () => {
    render(
      <AnswerText
        sentences={[
          {
            text: "Sources disagree.",
            marker: {
              number: 2,
              claimId: "c2",
              claimText: "Score",
              status: "contradicted",
              humanConfirmed: false,
            },
          },
        ]}
        activeClaimId={null}
        onSelectClaim={() => undefined}
      />,
    );
    expect(screen.getByRole("button", { name: /Contradicted/ })).toBeInTheDocument();
  });
});
