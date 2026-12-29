import type { ReactNode } from "react";

export function Kbd({ children }: { children: ReactNode }) {
  return (
    <kbd className="rounded-control border border-border-strong bg-surface px-1.5 py-0.5 font-mono text-meta text-fg-muted">
      {children}
    </kbd>
  );
}
