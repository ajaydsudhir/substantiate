import { cx } from "./cx";

/** Placeholder block. Decorative: loading text names the real stage (frontend plan 7.6). */
export function Skeleton({ className }: { className?: string }) {
  return (
    <div
      aria-hidden="true"
      className={cx("animate-pulse rounded-control bg-hover", className)}
    />
  );
}
