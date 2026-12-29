import { InvestigationItem } from "./InvestigationItem";

/** The questions of one session, oldest first, each with its answer. */
export function Conversation({
  sessionId,
  investigationIds,
}: {
  sessionId: string;
  investigationIds: string[];
}) {
  return (
    <div className="flex flex-col gap-6">
      {investigationIds.map((id) => (
        <InvestigationItem key={id} id={id} sessionId={sessionId} />
      ))}
    </div>
  );
}
