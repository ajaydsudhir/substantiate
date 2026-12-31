import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError, failure } from "../../src/api/client";
import { ReviewPanel } from "../../src/features/panel/ReviewPanel";

const decide = vi.fn();
let decideError: ApiError | null = null;

vi.mock("../../src/api/queries", () => ({
  useReview: () => ({
    data: {
      key: "k",
      reason: "before_answer",
      claim_id: "c1",
      claim_text: "Tool X supports JSON.",
      candidates: [],
      claims: [],
    },
    error: null,
    isPending: false,
  }),
  useDecide: () => ({
    mutate: (...args: unknown[]) => decide(...args),
    isPending: false,
    error: decideError,
  }),
}));

beforeEach(() => {
  decide.mockReset();
  decideError = null;
});

describe("a refused resume", () => {
  it("carries the names of the missing keys from the 422 detail", () => {
    const error = failure(new Response(null, { status: 422 }), {
      detail: {
        message: "missing key: set ANTHROPIC_API_KEY in the request or in .env",
        missing: ["ANTHROPIC_API_KEY"],
      },
    });

    expect(error.message).toBe(
      "missing key: set ANTHROPIC_API_KEY in the request or in .env",
    );
    expect(error.missingKeys).toEqual(["ANTHROPIC_API_KEY"]);
  });

  it("has no missing names for a plain string detail", () => {
    const error = failure(new Response(null, { status: 422 }), {
      detail: "claim id is not part of this run",
    });

    expect(error.message).toBe("claim id is not part of this run");
    expect(error.missingKeys).toEqual([]);
  });

  it("asks for the missing provider key only", () => {
    decideError = new ApiError(422, "missing key", null, ["ANTHROPIC_API_KEY"]);

    render(<ReviewPanel investigationId="i1" sessionId="s1" waiting />);

    expect(screen.getByLabelText("Anthropic API key")).toBeInTheDocument();
    expect(screen.queryByLabelText("OpenAI API key")).not.toBeInTheDocument();
    expect(screen.queryByLabelText("Gemini API key")).not.toBeInTheDocument();
  });

  it("sends the typed key with this decision only", async () => {
    decideError = new ApiError(422, "missing key", null, ["ANTHROPIC_API_KEY"]);
    const user = userEvent.setup();

    render(<ReviewPanel investigationId="i1" sessionId="s1" waiting />);
    await user.click(screen.getByRole("button", { name: "Confirm" }));
    await user.type(screen.getByLabelText("Anthropic API key"), "sk-typed");
    await user.click(screen.getByRole("button", { name: "Send decisions" }));

    expect(decide).toHaveBeenCalledTimes(1);
    const sent = decide.mock.calls[0]?.[0] as { body: { keys?: unknown } };
    expect(sent.body.keys).toEqual({ anthropic_api_key: "sk-typed" });
  });
});
