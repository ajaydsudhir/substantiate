import type { InputHTMLAttributes } from "react";
import { cx } from "./cx";

export interface SwitchProps extends Omit<
  InputHTMLAttributes<HTMLInputElement>,
  "type" | "role"
> {
  label: string;
}

/** Native checkbox with role="switch": Space toggles it, and the label is its name. */
export function Switch({ label, className, ...props }: SwitchProps) {
  return (
    <label
      className={cx(
        "inline-flex cursor-pointer items-center gap-2 text-ui text-fg",
        className,
      )}
    >
      <input type="checkbox" role="switch" className="peer sr-only" {...props} />
      <span
        aria-hidden="true"
        className="relative inline-block h-5 w-9 rounded-full bg-border-strong transition-colors duration-(--duration-fast) before:absolute before:top-0.5 before:left-0.5 before:size-4 before:rounded-full before:bg-surface before:transition-transform before:duration-(--duration-fast) peer-checked:bg-accent peer-checked:before:translate-x-4 peer-focus-visible:outline-2 peer-focus-visible:outline-offset-2 peer-focus-visible:outline-focus"
      />
      {label}
    </label>
  );
}
