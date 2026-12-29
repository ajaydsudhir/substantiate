import type { ReactNode } from "react";
import { cx } from "./cx";

export interface ChipProps {
  children: ReactNode;
  /** When set, the chip shows a remove button. The chip removes itself through this. */
  onRemove?: () => void;
  className?: string;
}

export function Chip({ children, onRemove, className }: ChipProps) {
  return (
    <span
      className={cx(
        "inline-flex items-center gap-1 rounded-control border border-border bg-raised px-2 py-0.5 text-dense text-fg",
        className,
      )}
    >
      {children}
      {onRemove ? (
        <button
          type="button"
          onClick={onRemove}
          aria-label={`Remove ${typeof children === "string" ? children : "option"}`}
          className="ml-1 inline-flex size-5 items-center justify-center rounded-control text-fg-muted hover:bg-hover hover:text-fg"
        >
          ×
        </button>
      ) : null}
    </span>
  );
}
