import { describe, expect, it } from "vitest";
import type { ActivityEvent } from "../../src/api/types";
import { summarizeActivity } from "../../src/lib/activity";

function event(
  kind: "start" | "end",
  node: string,
  at: string,
  extra: Partial<ActivityEvent> = {},
): ActivityEvent {
  return {
    event: kind,
    node,
    agent: node === "investigate" ? "scout" : "orchestrator",
    claim: null,
    at,
    ...extra,
  };
}

describe("summarizeActivity", () => {
  it("pairs a start with its end and leaves nothing running", () => {
    const { rows, current } = summarizeActivity([
      event("start", "plan", "2027-01-01T10:00:00Z"),
      event("end", "plan", "2027-01-01T10:00:01Z"),
    ]);
    expect(rows).toHaveLength(1);
    expect(rows[0]?.endedAt).toBe("2027-01-01T10:00:01Z");
    expect(current).toBeNull();
  });

  it("shows the node that is running now, with its agent and claim", () => {
    const { current } = summarizeActivity([
      event("start", "plan", "2027-01-01T10:00:00Z"),
      event("end", "plan", "2027-01-01T10:00:01Z"),
      event("start", "investigate", "2027-01-01T10:00:02Z", { claim: "Margin rose." }),
    ]);
    expect(current).toMatchObject({
      node: "investigate",
      agent: "scout",
      claim: "Margin rose.",
      endedAt: null,
    });
  });

  it("with parallel starts of one node, one end closes one start and one stays running", () => {
    // An end event names the node, not the claim, so which start it closes is not known.
    const { rows, current } = summarizeActivity([
      event("start", "investigate", "2027-01-01T10:00:00Z", { claim: "A" }),
      event("start", "investigate", "2027-01-01T10:00:00Z", { claim: "B" }),
      event("end", "investigate", "2027-01-01T10:00:05Z"),
    ]);
    expect(rows.filter((row) => row.endedAt === null)).toHaveLength(1);
    expect(current).not.toBeNull();
  });

  it("shows an end with no recorded start as finished at once", () => {
    const { rows } = summarizeActivity([event("end", "answer", "2027-01-01T10:00:09Z")]);
    expect(rows).toHaveLength(1);
    expect(rows[0]?.endedAt).toBe("2027-01-01T10:00:09Z");
  });
});
