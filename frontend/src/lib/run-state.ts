import type { InvestigationDetail } from "../api/types";

/** Run states of frontend plan 7.6. `submitting` exists before the first snapshot arrives. */
export type RunState =
  "idle" | "submitting" | "running" | "paused" | "answered" | "failed" | "cancelled";

export function runStateOf(
  detail: InvestigationDetail | undefined,
  submitting = false,
): RunState {
  if (!detail) return submitting ? "submitting" : "idle";
  switch (detail.status) {
    case "running":
      return "running";
    case "awaiting_review":
      return "paused";
    case "answered":
      return "answered";
    case "failed":
      return "failed";
    case "cancelled":
      return "cancelled";
    default:
      // An unknown status is shown as running, so the page keeps polling. It is not guessed.
      return "running";
  }
}

export function isActive(state: RunState): boolean {
  return state === "submitting" || state === "running" || state === "paused";
}
