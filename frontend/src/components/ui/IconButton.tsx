import type { ButtonHTMLAttributes, ReactNode } from "react";
import { cx } from "./cx";

export interface IconButtonProps extends Omit<
  ButtonHTMLAttributes<HTMLButtonElement>,
  "children"
> {
  /** Required: an icon alone has no accessible name without it. */
  label: string;
  icon: ReactNode;
}

export function IconButton({
  label,
  icon,
  className,
  type = "button",
  ...props
}: IconButtonProps) {
  return (
    <button
      type={type}
      aria-label={label}
      title={label}
      className={cx(
        "inline-flex size-11 items-center justify-center rounded-control text-fg-muted hover:bg-hover hover:text-fg disabled:opacity-50 md:size-8",
        className,
      )}
      {...props}
    >
      {icon}
    </button>
  );
}
