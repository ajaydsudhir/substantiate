import { describe, expect, it } from "vitest";
import { isDark } from "../../src/state/theme";

describe("isDark", () => {
  it("follows an explicit choice regardless of the system", () => {
    expect(isDark("dark", false)).toBe(true);
    expect(isDark("light", true)).toBe(false);
  });

  it("follows the system when the choice is system", () => {
    expect(isDark("system", true)).toBe(true);
    expect(isDark("system", false)).toBe(false);
  });
});
