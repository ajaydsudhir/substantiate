import { Fragment } from "react";

/** Values as text. Objects and arrays are shown as JSON, so nothing is hidden or guessed. */
export function formatValue(value: unknown): string {
  if (typeof value === "string") return value;
  if (value === null || value === undefined) return "null";
  return JSON.stringify(value);
}

/** Every key a trace step recorded, as it comes. Unknown keys are shown under their own name. */
export function DecisionList({ decision }: { decision: Record<string, unknown> }) {
  const entries = Object.entries(decision);
  if (entries.length === 0)
    return <p className="text-meta text-fg-muted">No values were recorded.</p>;
  return (
    <dl className="mt-1 grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 text-meta">
      {entries.map(([key, value]) => (
        <Fragment key={key}>
          <dt className="text-fg-muted">{key}</dt>
          <dd className="break-all">
            <code>{formatValue(value)}</code>
          </dd>
        </Fragment>
      ))}
    </dl>
  );
}
