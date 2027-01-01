import type { ActivityRow } from "../../lib/activity";
import { AGENT_LABEL, STAGE_LABEL } from "../../copy/strings";
import { formatElapsed } from "../../lib/elapsed";

/** The latest steps of a running question: which agent works on what, and for how long. */
export function LiveActivity({ rows, now }: { rows: ActivityRow[]; now: number }) {
  if (rows.length === 0) return null;
  return (
    <section aria-label="Live activity" className="flex flex-col gap-1">
      <h3 className="text-ui font-medium">Activity</h3>
      <ol className="flex flex-col gap-1 text-dense text-fg-muted">
        {rows.slice(-15).map((row, index) => (
          <li key={index} className="flex flex-wrap gap-x-2">
            <span className="text-fg">{AGENT_LABEL[row.agent] ?? row.agent}</span>
            <span>{STAGE_LABEL[row.node] ?? row.node}</span>
            {row.claim ? <span className="max-w-full truncate">— {row.claim}</span> : null}
            <span>
              {row.endedAt
                ? `done in ${formatElapsed(row.startedAt, Date.parse(row.endedAt))}`
                : `running · ${formatElapsed(row.startedAt, now)}`}
            </span>
          </li>
        ))}
      </ol>
    </section>
  );
}
