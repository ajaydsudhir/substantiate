import * as RadixMenu from "@radix-ui/react-dropdown-menu";
import type { ReactNode } from "react";

// Arrow keys move through items; Escape closes the menu and returns focus to its trigger.

export const DropdownMenuRoot = RadixMenu.Root;
export const DropdownMenuTrigger = RadixMenu.Trigger;

export function DropdownMenuContent({ children }: { children: ReactNode }) {
  return (
    <RadixMenu.Portal>
      <RadixMenu.Content
        sideOffset={6}
        collisionPadding={8}
        className="z-50 min-w-48 rounded-panel border border-border bg-raised p-1 text-ui text-fg shadow-float"
      >
        {children}
      </RadixMenu.Content>
    </RadixMenu.Portal>
  );
}

export function DropdownMenuItem({
  children,
  onSelect,
  disabled,
}: {
  children: ReactNode;
  onSelect?: () => void;
  disabled?: boolean;
}) {
  return (
    <RadixMenu.Item
      onSelect={onSelect}
      disabled={disabled}
      className="flex min-h-11 cursor-default items-center rounded-control px-2 outline-none data-[disabled]:opacity-50 data-[highlighted]:bg-hover md:min-h-8"
    >
      {children}
    </RadixMenu.Item>
  );
}
