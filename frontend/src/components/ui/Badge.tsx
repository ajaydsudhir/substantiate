import type { ReactNode } from "react";
import { cx } from "./cx";

export type BadgeTone = "neutral" | "success" | "warning" | "danger";

// Text uses the contrast-safe variant; the fill is for borders and icons only (10.1).
const tones: Record<BadgeTone, string> = {
  neutral: "border-border-strong text-fg-muted",
  success: "border-success text-success-text",
  warning: "border-warning text-warning-text",
  danger: "border-danger text-danger-text",
};

/** A status label. Always carries text, so colour is never the only signal. */
export function Badge({
  tone = "neutral",
  children,
}: {
  tone?: BadgeTone;
  children: ReactNode;
}) {
  return (
    <span
      className={cx(
        "inline-flex items-center gap-1 rounded-control border px-1.5 py-0.5 text-meta font-medium",
        tones[tone],
      )}
    >
      {children}
    </span>
  );
}
