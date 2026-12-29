import * as RadixPopover from "@radix-ui/react-popover";
import type { ReactNode } from "react";
import { cx } from "./cx";

// Escape closes the popover and returns focus to its trigger (Radix FocusScope).

export const PopoverRoot = RadixPopover.Root;
export const PopoverTrigger = RadixPopover.Trigger;

export function PopoverContent({
  children,
  className,
}: {
  children: ReactNode;
  className?: string;
}) {
  return (
    <RadixPopover.Portal>
      <RadixPopover.Content
        sideOffset={6}
        collisionPadding={8}
        className={cx(
          "z-50 w-72 rounded-panel border border-border bg-raised p-3 text-ui text-fg shadow-float",
          className,
        )}
      >
        {children}
      </RadixPopover.Content>
    </RadixPopover.Portal>
  );
}
