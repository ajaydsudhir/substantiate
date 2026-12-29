// @vitest-environment node
import { describe, expect, it } from "vitest";
import { readTokenBlock } from "./tokens";

// WCAG 2.2 relative luminance and contrast ratio (frontend plan 10.1).
function luminance(hex: string): number {
  const channels = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255);
  const [r, g, b] = channels.map((c) =>
    c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4,
  );
  return 0.2126 * (r ?? 0) + 0.7152 * (g ?? 0) + 0.0722 * (b ?? 0);
}

export function contrast(a: string, b: string): number {
  const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x) as [number, number];
  return (hi + 0.05) / (lo + 0.05);
}

// Text on any surface must reach 4.5:1 (AA normal text).
const TEXT_PAIRS: Array<[string, string]> = [
  ["--text-primary", "--bg-canvas"],
  ["--text-primary", "--bg-sidebar"],
  ["--text-primary", "--bg-surface"],
  ["--text-primary", "--bg-raised"],
  ["--text-primary", "--bg-hover"],
  ["--text-secondary", "--bg-canvas"],
  ["--text-secondary", "--bg-sidebar"],
  ["--text-secondary", "--bg-surface"],
  ["--text-tertiary", "--bg-canvas"],
  ["--text-tertiary", "--bg-surface"],
  ["--accent", "--bg-surface"],
  ["--accent-fg", "--accent"],
  ["--state-success-text", "--bg-surface"],
  ["--state-warning-text", "--bg-surface"],
  ["--state-danger-text", "--bg-surface"],
];

// Fills, borders and icons: 3:1 (WCAG 1.4.11). Focus is always visible on canvas and surface.
const NON_TEXT_PAIRS: Array<[string, string]> = [
  ["--state-success", "--bg-surface"],
  ["--state-warning", "--bg-surface"],
  ["--state-danger", "--bg-surface"],
  ["--state-neutral", "--bg-surface"],
  ["--focus-ring", "--bg-canvas"],
  ["--focus-ring", "--bg-surface"],
  ["--border-strong", "--bg-surface"],
  ["--border-strong", "--bg-canvas"],
];

const THEMES = [
  ["light", ":root"],
  ["dark", ".dark"],
] as const;

describe.each(THEMES)("%s theme", (_name, selector) => {
  const tokens = readTokenBlock(selector);

  it("defines the same token names as the light theme", () => {
    expect(Object.keys(tokens).sort()).toEqual(Object.keys(readTokenBlock(":root")).sort());
  });

  it.each(TEXT_PAIRS)("text %s on %s is at least 4.5:1", (fg, bg) => {
    const ratio = contrast(tokens[fg] ?? "", tokens[bg] ?? "");
    expect(ratio, `${fg} on ${bg}`).toBeGreaterThanOrEqual(4.5);
  });

  it.each(NON_TEXT_PAIRS)("%s on %s is at least 3:1", (fg, bg) => {
    const ratio = contrast(tokens[fg] ?? "", tokens[bg] ?? "");
    expect(ratio, `${fg} on ${bg}`).toBeGreaterThanOrEqual(3);
  });
});
