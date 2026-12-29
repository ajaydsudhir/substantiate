import { cx } from "../ui/cx";

export interface SourceChip {
  key: string;
  display: string;
  claimCount: number;
}

/** Distinct sources of an answer as chips. Opens the Sources tab. */
export function SourcesRow({
  sources,
  onOpen,
}: {
  sources: SourceChip[];
  onOpen: () => void;
}) {
  if (sources.length === 0) return null;
  return (
    <div
      role="group"
      aria-label="Sources in this answer"
      className="flex flex-wrap items-center gap-2"
    >
      <span className="text-meta text-fg-subtle">Sources</span>
      {sources.map((source) => (
        <button
          key={source.key}
          type="button"
          onClick={onOpen}
          className={cx(
            "inline-flex min-h-8 items-center gap-1 rounded-control border border-border bg-raised px-2 text-dense text-fg hover:bg-hover",
          )}
        >
          {source.display}
          <span className="text-meta text-fg-muted">{source.claimCount}</span>
        </button>
      ))}
    </div>
  );
}
