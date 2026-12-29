import type { ReactNode } from "react";
import { useId } from "react";
import { Button } from "./Button";
import { Tooltip } from "./Tooltip";

/**
 * A control that does not exist yet. It stays focusable (aria-disabled, not disabled) so its
 * reason reaches keyboard and screen reader users, through a tooltip and a description.
 */
export function UnavailableControl({
  icon,
  label,
  reason,
}: {
  icon: ReactNode;
  label: string;
  reason: string;
}) {
  const reasonId = useId();
  return (
    <>
      <Tooltip content={reason}>
        <Button
          variant="ghost"
          aria-disabled="true"
          aria-describedby={reasonId}
          onClick={(event) => event.preventDefault()}
          className="opacity-50"
        >
          {icon}
          {label}
        </Button>
      </Tooltip>
      <span id={reasonId} className="sr-only">
        {reason}
      </span>
    </>
  );
}
