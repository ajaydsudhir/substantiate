/**
 * Formats a decimal USD string for display. Works on the string, never on a float, so a
 * value such as "0.002253" keeps every digit (frontend plan 7.4).
 * At least two decimals; trailing zeros beyond two are dropped.
 */
export function formatUsd(value: string | null | undefined): string | null {
  if (value === null || value === undefined) return null;
  const match = /^(\d+)(?:\.(\d+))?$/.exec(value.trim());
  if (!match) return null;
  const whole = match[1] ?? "0";
  const fraction = match[2] ?? "";
  const padded =
    fraction.length < 2
      ? fraction.padEnd(2, "0")
      : fraction.replace(/0+$/, "").padEnd(2, "0");
  return `$${whole}.${padded}`;
}
