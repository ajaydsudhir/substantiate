import type { ReactNode } from "react";

/** What happened, what to do, and a retry where the API allows it (frontend plan 10.6). */
export function ErrorState({
  title,
  detail,
  action,
}: {
  title: string;
  detail: string;
  action?: ReactNode;
}) {
  return (
    <div
      role="alert"
      className="flex flex-col items-start gap-2 rounded-panel border border-danger p-4"
    >
      <p className="font-medium text-danger-text">{title}</p>
      <p className="text-ui text-fg-muted">{detail}</p>
      {action}
    </div>
  );
}
