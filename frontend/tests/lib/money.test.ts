import { describe, expect, it } from "vitest";
import { formatUsd } from "../../src/lib/money";

describe("formatUsd", () => {
  it.each([
    ["0.5", "$0.50"],
    ["0.03", "$0.03"],
    ["0.10", "$0.10"],
    ["1", "$1.00"],
    ["0.000000", "$0.00"],
  ])("formats %s as %s", (input, expected) => {
    expect(formatUsd(input)).toBe(expected);
  });

  it("keeps every digit of a six-decimal value (never parsed as a float)", () => {
    expect(formatUsd("0.002253")).toBe("$0.002253");
  });

  it("returns null for missing or malformed values", () => {
    expect(formatUsd(null)).toBeNull();
    expect(formatUsd(undefined)).toBeNull();
    expect(formatUsd("abc")).toBeNull();
    expect(formatUsd("-1.00")).toBeNull();
  });
});
