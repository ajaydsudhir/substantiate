import { describe, expect, it } from "vitest";
import { isNewProgress, retryDelayMs, type Progress } from "../../src/lib/progress";

const running: Progress = { status: "running", stage: "plan", steps: 3, activity_count: 4 };

describe("isNewProgress", () => {
  it("accepts the first event", () => {
    expect(isNewProgress(null, running)).toBe(true);
  });

  it("accepts a later step", () => {
    expect(isNewProgress(running, { ...running, steps: 4 })).toBe(true);
  });

  it("drops a repeated event after a reconnect", () => {
    expect(isNewProgress(running, { ...running })).toBe(false);
  });

  it("drops an older step", () => {
    expect(isNewProgress(running, { ...running, steps: 2 })).toBe(false);
  });

  it("accepts a new activity event at the same step, so the live list updates", () => {
    expect(isNewProgress(running, { ...running, activity_count: 5 })).toBe(true);
  });

  it("drops an older activity count at the same step", () => {
    expect(isNewProgress(running, { ...running, activity_count: 3 })).toBe(false);
  });

  it("accepts a status change at the same step, such as a pause for review", () => {
    expect(isNewProgress(running, { ...running, status: "awaiting_review" })).toBe(true);
  });
});

describe("retryDelayMs", () => {
  it("doubles from one second and stops at fifteen", () => {
    expect([1, 2, 3, 4, 5, 6].map(retryDelayMs)).toEqual([
      1000, 2000, 4000, 8000, 15000, 15000,
    ]);
  });
});
