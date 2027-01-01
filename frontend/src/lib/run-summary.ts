/** Chips for what the person chose on a question, in the order they are shown. */
const SWITCHES: ReadonlyArray<readonly [string, string]> = [
  ["review", "Review"],
  ["review_before_answer", "Review before answer"],
  ["low_cost", "Low cost"],
];

/** Chip labels for the options that were chosen. `source` shows only when not "all". */
export function optionLabels(options: Record<string, boolean | string>): string[] {
  const labels: string[] = [];
  if (options.mode === "fast") labels.push("Fast mode · 5 min");
  if (options.source === "github") labels.push("GitHub only");
  for (const [key, label] of SWITCHES) {
    if (options[key] === true) labels.push(label);
  }
  return labels;
}

/** "Took 42 s" or "Took 2 min 5 s" from the question time to the end of the run. */
export function durationText(startIso: string, endIso: string | null): string | null {
  if (endIso === null) return null;
  const start = Date.parse(startIso);
  const end = Date.parse(endIso);
  if (Number.isNaN(start) || Number.isNaN(end)) return null;
  const seconds = Math.max(0, Math.round((end - start) / 1000));
  if (seconds < 60) return `Took ${seconds} s`;
  return `Took ${Math.floor(seconds / 60)} min ${seconds % 60} s`;
}

/**
 * "3 of 4 claims supported (75%)". This is the share of claims the evidence check
 * supports. It is not a calibrated confidence (see domain/answer_confidence.py).
 */
export function supportedText(supported: number, total: number): string | null {
  if (total === 0) return null;
  const percent = Math.round((supported / total) * 100);
  return `${supported} of ${total} claims supported (${percent}%)`;
}
