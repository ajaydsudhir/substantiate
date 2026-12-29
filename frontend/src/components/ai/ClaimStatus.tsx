import {
  Circle,
  CircleCheck,
  CircleDashed,
  CircleDot,
  CircleX,
  type LucideIcon,
} from "lucide-react";
import { VERIFICATION_LABEL } from "../../copy/strings";
import { cx } from "../ui/cx";

interface Signal {
  icon: LucideIcon;
  text: string;
  /** Icon colour. The text is always shown with its icon (frontend plan 8.5). */
  tone: string;
}

const SIGNALS: Record<string, Signal> = {
  supported: { icon: CircleCheck, text: "text-success-text", tone: "text-success" },
  partially_supported: { icon: CircleDot, text: "text-warning-text", tone: "text-warning" },
  contradicted: { icon: CircleX, text: "text-danger-text", tone: "text-danger" },
  pending: { icon: CircleDashed, text: "text-fg-muted", tone: "text-neutral" },
  insufficient: { icon: Circle, text: "text-fg-muted", tone: "text-neutral" },
};

/** Icon and label for a claim's verification status. Colour is never the only signal. */
export function ClaimStatus({ status, className }: { status: string; className?: string }) {
  const signal = SIGNALS[status] ?? SIGNALS.pending;
  const Icon = signal?.icon ?? CircleDashed;
  return (
    <span
      className={cx(
        "inline-flex items-center gap-1 text-dense font-medium",
        signal?.text,
        className,
      )}
    >
      <Icon aria-hidden="true" className={cx("size-4", signal?.tone)} />
      {VERIFICATION_LABEL[status] ?? "Other status"}
    </span>
  );
}
