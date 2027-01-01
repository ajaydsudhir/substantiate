import type { ActivityEvent } from "../api/types";

/** One node's work: started, and finished once its end event arrives. */
export interface ActivityRow {
  node: string;
  agent: string;
  claim: string | null;
  startedAt: string;
  endedAt: string | null;
}

/**
 * Pairs each node's start with its end, in the order the events came. A node that ends
 * without a recorded start is shown as finished at once. `current` is the latest row still
 * running, or null when nothing runs.
 */
export function summarizeActivity(events: ActivityEvent[]): {
  rows: ActivityRow[];
  current: ActivityRow | null;
} {
  const rows: ActivityRow[] = [];
  for (const event of events) {
    const agent = event.agent ?? event.node;
    if (event.event === "start") {
      rows.push({
        node: event.node,
        agent,
        claim: event.claim,
        startedAt: event.at,
        endedAt: null,
      });
      continue;
    }
    const open = [...rows]
      .reverse()
      .find((row) => row.node === event.node && row.endedAt === null);
    if (open) {
      open.endedAt = event.at;
    } else {
      rows.push({
        node: event.node,
        agent,
        claim: event.claim,
        startedAt: event.at,
        endedAt: event.at,
      });
    }
  }
  const current = [...rows].reverse().find((row) => row.endedAt === null) ?? null;
  return { rows, current };
}
