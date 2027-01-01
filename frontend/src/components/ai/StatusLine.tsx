/** One line of run or answer status, in reading order. */
export function StatusLine({ items }: { items: string[] }) {
  return (
    <p role="status" className="text-dense text-fg-muted">
      {items.filter(Boolean).join(" · ")}
    </p>
  );
}
