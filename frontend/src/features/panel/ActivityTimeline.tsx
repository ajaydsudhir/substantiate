import { useTrace } from "../../api/queries";
import { errorMessage } from "../../api/errors";
import { DecisionList } from "../../components/ai/DecisionList";
import { EmptyState } from "../../components/ui/EmptyState";
import { ErrorState } from "../../components/ui/ErrorState";
import { Skeleton } from "../../components/ui/Skeleton";
import { AGENT_LABEL, STAGE_LABEL, STEP_STATUS_LABEL } from "../../copy/strings";
import { formatUsd } from "../../lib/money";
import type { RunState } from "../../lib/run-state";
import { stepStatus } from "../../lib/timeline";

/**
 * The run's steps in order: status, stage, cost, and each step's recorded values. A stage the
 * UI does not know is shown under its raw name (frontend plan 11.1).
 */
export function ActivityTimeline({
  investigationId,
  sessionId,
  state,
  failure,
}: {
  investigationId: string;
  sessionId: string;
  state: RunState;
  failure: string | null;
}) {
  const { data, error, isPending } = useTrace(investigationId, sessionId, true);

  return (
    <div className="flex flex-col gap-3">
      {state === "failed" ? (
        <p role="alert" className="text-ui text-danger-text">
          Failed: {failure ?? "no reason was recorded"}
        </p>
      ) : null}
      {error ? (
        <ErrorState
          title="The run steps could not be loaded."
          detail={errorMessage(error)}
        />
      ) : isPending ? (
        <Skeleton className="h-32 w-full" />
      ) : !data || data.length === 0 ? (
        <EmptyState message="No steps have been recorded yet." />
      ) : (
        <ol aria-label="Run steps" className="flex flex-col gap-2">
          {data.map((event, index) => {
            const status = stepStatus(index, data.length, state);
            const stage = STAGE_LABEL[event.stage] ?? `Other step: ${event.stage}`;
            const cost = formatUsd(event.cost_usd);
            return (
              <li key={event.sequence} className="rounded-control border border-border p-2">
                <p className="text-dense font-medium">
                  {event.sequence}. {stage}
                </p>
                <p className="text-meta text-fg-muted">
                  {event.agent
                    ? (AGENT_LABEL[event.agent] ?? event.agent)
                    : "Agent not recorded"}
                  {` · ${STEP_STATUS_LABEL[status]}`}
                  {cost ? ` · ${cost}` : ""}
                </p>
                <details className="mt-1">
                  <summary className="cursor-pointer text-meta text-fg-muted">
                    Details
                  </summary>
                  <DecisionList decision={event.decision} />
                </details>
              </li>
            );
          })}
        </ol>
      )}
    </div>
  );
}
