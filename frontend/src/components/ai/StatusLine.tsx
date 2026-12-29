/** One line of run or answer status, in reading order (frontend plan 7.2). */
export function StatusLine({ items }: { items: string[] }) {
  return (
    <p role="status" className="text-dense text-fg-muted">
      {items.filter(Boolean).join(" · ")}
    </p>
  );
}
