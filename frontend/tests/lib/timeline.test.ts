import { describe, expect, it } from "vitest";
import { stepStatus } from "../../src/lib/timeline";

describe("stepStatus", () => {
  it("marks earlier steps complete and the last step by run state", () => {
    expect(stepStatus(0, 3, "running")).toBe("completed");
    expect(stepStatus(2, 3, "running")).toBe("running");
    expect(stepStatus(2, 3, "paused")).toBe("paused");
    expect(stepStatus(2, 3, "failed")).toBe("failed");
    expect(stepStatus(2, 3, "answered")).toBe("completed");
  });
});
