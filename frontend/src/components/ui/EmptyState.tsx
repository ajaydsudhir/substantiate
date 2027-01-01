import type { ReactNode } from "react";

/** One line of text and one action. No illustration. */
export function EmptyState({ message, action }: { message: string; action?: ReactNode }) {
  return (
    <div className="flex flex-col items-start gap-3 py-6 text-ui text-fg-muted">
      <p>{message}</p>
      {action}
    </div>
  );
}
