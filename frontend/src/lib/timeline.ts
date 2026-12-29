import type { RunState } from "./run-state";

export type StepStatus = "completed" | "running" | "failed" | "paused";

/**
 * Status of each trace step. Earlier steps are complete. The last step carries the run's state:
 * it is running, waiting for a decision, failed, or complete when the answer is written.
 */
export function stepStatus(index: number, count: number, state: RunState): StepStatus {
  if (index < count - 1) return "completed";
  switch (state) {
    case "running":
    case "submitting":
      return "running";
    case "paused":
      return "paused";
    case "failed":
      return "failed";
    default:
      return "completed";
  }
}
