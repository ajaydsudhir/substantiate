export interface Progress {
  status: string;
  stage: string | null;
  steps: number;
  /** Live-activity events so far. A node start changes this and no other field. */
  activity_count: number;
}

/**
 * Whether a progress event is news. A later step is news. The same step is news only when its
 * status or stage changed (a run that pauses for review keeps its step count). Older or repeated
 * events are dropped, so a reconnect never shows a stage twice (frontend plan 6.5).
 */
export function isNewProgress(last: Progress | null, next: Progress): boolean {
  if (last === null) return true;
  if (next.steps > last.steps) return true;
  if (next.steps < last.steps) return false;
  if (next.activity_count !== last.activity_count)
    return next.activity_count > last.activity_count;
  return next.status !== last.status || next.stage !== last.stage;
}

/** Wait before reconnect attempt `attempt` (1-based): 1 s, 2 s, 4 s and so on, at most 15 s. */
export function retryDelayMs(attempt: number): number {
  return Math.min(15_000, 1_000 * 2 ** Math.max(0, attempt - 1));
}
