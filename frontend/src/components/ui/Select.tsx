import type { SelectHTMLAttributes } from "react";
import { cx } from "./cx";

/** Native select: keyboard and screen reader behaviour come from the platform. */
export function Select({ className, ...props }: SelectHTMLAttributes<HTMLSelectElement>) {
  return (
    <select
      className={cx(
        "min-h-11 rounded-control border border-border-strong bg-surface px-3 text-ui text-fg md:min-h-8",
        className,
      )}
      {...props}
    />
  );
}
