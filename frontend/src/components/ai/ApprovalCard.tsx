import type { ReactNode } from "react";

/**
 * One decision the person can make. It states what is requested, the target, and the
 * consequence in one sentence, so the permission boundary is explicit (frontend plan 11.2).
 */
export function ApprovalCard({
  requested,
  target,
  consequence,
  children,
}: {
  requested: string;
  target: string;
  consequence: string;
  children: ReactNode;
}) {
  return (
    <section
      aria-label={requested}
      className="flex flex-col gap-2 rounded-control border border-border p-3"
    >
      <h4 className="text-ui font-medium">{requested}</h4>
      <p className="text-dense text-fg-muted">{target}</p>
      <p className="text-dense text-fg">{consequence}</p>
      <div className="flex flex-wrap items-center gap-2">{children}</div>
    </section>
  );
}
