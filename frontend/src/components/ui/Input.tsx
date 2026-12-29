import type { ComponentPropsWithRef } from "react";
import { cx } from "./cx";

const field =
  "w-full rounded-control border border-border-strong bg-surface px-3 py-2 text-ui text-fg placeholder:text-fg-subtle disabled:opacity-50";

export function Input({ className, ...props }: ComponentPropsWithRef<"input">) {
  return <input className={cx(field, "min-h-11 md:min-h-8", className)} {...props} />;
}

export function Textarea({ className, ...props }: ComponentPropsWithRef<"textarea">) {
  return <textarea className={cx(field, className)} {...props} />;
}
