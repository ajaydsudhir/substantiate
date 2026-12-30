import * as RadixTabs from "@radix-ui/react-tabs";
import type { ReactNode } from "react";
import { cx } from "./cx";

// Arrow keys move between triggers (roving focus); Home and End jump to the ends.

export const TabsRoot = RadixTabs.Root;

export function TabsList({ label, children }: { label: string; children: ReactNode }) {
  return (
    <RadixTabs.List
      aria-label={label}
      className="flex gap-0.5 overflow-x-auto border-b border-border"
    >
      {children}
    </RadixTabs.List>
  );
}

export function TabsTrigger({ value, children }: { value: string; children: ReactNode }) {
  return (
    <RadixTabs.Trigger
      value={value}
      className={cx(
        "min-h-11 border-b-2 border-transparent px-2 text-ui text-fg-muted hover:text-fg md:min-h-8",
        "data-[state=active]:border-accent data-[state=active]:text-fg",
      )}
    >
      {children}
    </RadixTabs.Trigger>
  );
}

export function TabsContent({ value, children }: { value: string; children: ReactNode }) {
  return (
    <RadixTabs.Content value={value} className="pt-3">
      {children}
    </RadixTabs.Content>
  );
}
