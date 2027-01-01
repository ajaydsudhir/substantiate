import { describe, expect, it } from "vitest";
import { DEFAULT_OPTIONS } from "../../src/lib/ask-body";
import { mergeDefaults } from "../../src/state/preferences";

describe("mergeDefaults", () => {
  it("gives a saved default from an older build the normal mode", () => {
    const saved = { defaults: { review: true, timeGate: true, source: "github" } };
    const merged = mergeDefaults(saved);
    expect(merged.mode).toBe("normal");
    expect(merged.review).toBe(true);
    expect(merged.source).toBe("github");
    expect(merged).not.toHaveProperty("timeGate");
  });

  it("uses the defaults when nothing is saved", () => {
    expect(mergeDefaults(undefined)).toEqual(DEFAULT_OPTIONS);
  });
});
