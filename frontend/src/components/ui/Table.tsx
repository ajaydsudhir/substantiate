import type { ReactNode, TableHTMLAttributes } from "react";
import { cx } from "./cx";

export interface TableProps extends TableHTMLAttributes<HTMLTableElement> {
  caption: string;
  children: ReactNode;
}

/** Data table. The caption names it for screen readers. Wide tables scroll inside their box. */
export function Table({ caption, className, children, ...props }: TableProps) {
  return (
    <div className="overflow-x-auto">
      <table className={cx("w-full border-collapse text-ui text-fg", className)} {...props}>
        <caption className="sr-only">{caption}</caption>
        {children}
      </table>
    </div>
  );
}
