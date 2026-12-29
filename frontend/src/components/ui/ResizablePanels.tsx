import {
  Group,
  Panel,
  Separator,
  type GroupProps,
  type PanelProps,
} from "react-resizable-panels";
import { cx } from "./cx";

// Separators move with the arrow keys in 5% steps. Panels collapse below minSize when collapsible.

export function ResizableGroup({ className, ...props }: GroupProps) {
  return <Group className={cx("h-full w-full", className)} {...props} />;
}

export function ResizablePanel({ className, ...props }: PanelProps) {
  return <Panel className={cx("min-w-0", className)} {...props} />;
}

export function ResizeHandle({ label }: { label: string }) {
  return (
    <Separator
      aria-label={label}
      className="w-px bg-border outline-none hover:bg-border-strong focus-visible:bg-focus data-[separator=active]:bg-accent"
    />
  );
}
