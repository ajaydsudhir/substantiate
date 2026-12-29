import { useState } from "react";
import { DecisionList } from "../../components/ai/DecisionList";
import { useTrace } from "../../api/queries";
import type { TraceEvent } from "../../api/types";
import { ErrorState } from "../../components/ui/ErrorState";
import { Skeleton } from "../../components/ui/Skeleton";
import { errorMessage } from "../../api/errors";
import { formatUsd } from "../../lib/money";

function TraceList({
  investigationId,
  sessionId,
}: {
  investigationId: string;
  sessionId: string;
}) {
  const { data, error, isPending } = useTrace(investigationId, sessionId, {
    enabled: true,
    live: false,
  });
  if (error)
    return (
      <ErrorState title="The run steps could not be loaded." detail={errorMessage(error)} />
    );
  if (isPending) return <Skeleton className="h-24 w-full" />;
  const events: TraceEvent[] = data ?? [];
  if (events.length === 0)
    return <p className="text-dense text-fg-muted">No steps were recorded.</p>;

  return (
    <ol className="flex flex-col gap-3">
      {events.map((event) => (
        <li key={event.sequence} className="rounded-control border border-border p-2">
          <p className="text-dense font-medium">
            {event.sequence}. {event.stage}
            {formatUsd(event.cost_usd) ? ` · ${formatUsd(event.cost_usd)}` : ""}
          </p>
          <DecisionList decision={event.decision} />
        </li>
      ))}
    </ol>
  );
}

/**
 * One run's trace, in order. It loads only when opened. Every decision key is shown as it
 * comes: the strong, typed view needs structured retrieval fields that the API does not return yet.
 */
export function RetrievalInspector({
  investigationId,
  sessionId,
  query,
}: {
  investigationId: string;
  sessionId: string;
  query: string;
}) {
  const [open, setOpen] = useState(false);
  return (
    <details
      className="rounded-control border border-border p-2"
      onToggle={(event) => setOpen(event.currentTarget.open)}
    >
      <summary className="cursor-pointer text-ui">{query}</summary>
      <div className="mt-2">
        {open ? (
          <TraceList investigationId={investigationId} sessionId={sessionId} />
        ) : null}
      </div>
    </details>
  );
}
