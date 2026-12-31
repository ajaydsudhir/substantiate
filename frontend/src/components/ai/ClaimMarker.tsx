import { HUMAN_CONFIRMED_LABEL, VERIFICATION_LABEL } from "../../copy/strings";
import { cx } from "../ui/cx";

export interface ClaimMarkerProps {
  number: number;
  claimText: string;
  status: string;
  humanConfirmed?: boolean;
  active: boolean;
  onSelect: () => void;
}

/** A numbered marker after a sentence. Selecting it opens the claim's evidence. */
export function ClaimMarker({
  number,
  claimText,
  status,
  humanConfirmed = false,
  active,
  onSelect,
}: ClaimMarkerProps) {
  const label = humanConfirmed
    ? HUMAN_CONFIRMED_LABEL
    : (VERIFICATION_LABEL[status] ?? "Other status");
  return (
    <button
      type="button"
      onClick={onSelect}
      aria-pressed={active}
      aria-label={`Claim ${number}, ${label}: ${claimText}`}
      className={cx(
        "mx-0.5 inline-flex min-h-6 min-w-6 items-center justify-center rounded-control border px-1 align-super text-meta font-medium",
        active
          ? "border-accent bg-accent text-on-accent"
          : "border-border-strong text-fg-muted hover:bg-hover hover:text-fg",
        status === "contradicted" && !active && "border-danger text-danger-text",
      )}
    >
      {number}
    </button>
  );
}
