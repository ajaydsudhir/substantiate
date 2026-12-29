import type { InputHTMLAttributes } from "react";
import { cx } from "./cx";

export interface CheckboxProps extends Omit<InputHTMLAttributes<HTMLInputElement>, "type"> {
  label: string;
}

/** Native checkbox. Space toggles it. */
export function Checkbox({ label, className, ...props }: CheckboxProps) {
  return (
    <label
      className={cx(
        "inline-flex cursor-pointer items-center gap-2 text-ui text-fg",
        className,
      )}
    >
      <input type="checkbox" className="size-4 accent-accent" {...props} />
      {label}
    </label>
  );
}
