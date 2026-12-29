import * as RadixDialog from "@radix-ui/react-dialog";
import type { ReactNode } from "react";
import { cx } from "./cx";

// Radix traps focus in the content, closes on Escape and returns focus to the trigger.

export const DialogRoot = RadixDialog.Root;
export const DialogTrigger = RadixDialog.Trigger;
export const DialogClose = RadixDialog.Close;

export interface DialogContentProps {
  title: string;
  description?: string;
  children: ReactNode;
  className?: string;
}

export function DialogContent({
  title,
  description,
  children,
  className,
}: DialogContentProps) {
  return (
    <RadixDialog.Portal>
      <RadixDialog.Overlay className="fixed inset-0 bg-fg/30" />
      <RadixDialog.Content
        className={cx(
          "fixed top-1/2 left-1/2 w-[min(32rem,calc(100vw-2rem))] -translate-x-1/2 -translate-y-1/2 rounded-panel border border-border bg-raised p-5 text-fg shadow-float",
          className,
        )}
      >
        <RadixDialog.Title className="text-section font-medium">{title}</RadixDialog.Title>
        {description ? (
          <RadixDialog.Description className="mt-1 text-ui text-fg-muted">
            {description}
          </RadixDialog.Description>
        ) : null}
        <div className="mt-4">{children}</div>
      </RadixDialog.Content>
    </RadixDialog.Portal>
  );
}

export interface DrawerContentProps extends DialogContentProps {
  /** Left: sidebar drawer. Right: evidence drawer. Bottom: sheet on mobile. */
  side: "left" | "right" | "bottom";
}

export function DrawerContent({ side, title, description, children }: DrawerContentProps) {
  const placement = {
    left: "top-0 left-0 h-full w-[min(20rem,85vw)] border-r",
    right: "top-0 right-0 h-full w-[min(24rem,100vw)] border-l",
    bottom: "right-0 bottom-0 left-0 max-h-[80vh] rounded-t-panel border-t",
  }[side];
  return (
    <RadixDialog.Portal>
      <RadixDialog.Overlay className="fixed inset-0 bg-fg/30" />
      <RadixDialog.Content
        className={cx(
          "fixed overflow-y-auto border-border bg-raised p-5 text-fg",
          placement,
        )}
      >
        <RadixDialog.Title className="text-section font-medium">{title}</RadixDialog.Title>
        {description ? (
          <RadixDialog.Description className="mt-1 text-ui text-fg-muted">
            {description}
          </RadixDialog.Description>
        ) : null}
        <div className="mt-4">{children}</div>
      </RadixDialog.Content>
    </RadixDialog.Portal>
  );
}
