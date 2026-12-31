import { render, screen, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { TraceEvent } from "../../src/api/types";
import { ActivityTimeline } from "../../src/features/panel/ActivityTimeline";

const trace = vi.fn();

vi.mock("../../src/api/queries", () => ({
  useTrace: (...args: unknown[]) => trace(...args),
}));

function event(overrides: Partial<TraceEvent>): TraceEvent {
  return {
    sequence: 0,
    stage: "verify",
    decision: {},
    cost_usd: "0.000000",
    agent: null,
    ...overrides,
  };
}

function renderSteps(events: TraceEvent[]) {
  trace.mockReturnValue({ data: events, error: null, isPending: false });
  render(
    <ActivityTimeline
      investigationId="i1"
      sessionId="s1"
      state="answered"
      failure={null}
    />,
  );
  return within(screen.getByRole("list", { name: "Run steps" })).getAllByRole("listitem");
}

beforeEach(() => trace.mockReset());

describe("ActivityTimeline", () => {
  it("names the agent that made each step", () => {
    const [step] = renderSteps([event({ agent: "verifier", cost_usd: "0.012000" })]);

    expect(step).toHaveTextContent("Verifier");
  });

  it("shows the budget spent on a step, even when it is zero", () => {
    const [step] = renderSteps([event({ cost_usd: "0.000000" })]);

    expect(step).toHaveTextContent("$0.00");
  });

  it("says so when a step was recorded without an agent", () => {
    const [step] = renderSteps([event({ agent: null })]);

    expect(step).toHaveTextContent("Agent not recorded");
  });
});
