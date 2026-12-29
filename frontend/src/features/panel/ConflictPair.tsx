import type { CitedEvidence } from "../../api/types";
import type { Conflict } from "../../lib/evidence";
import { RELATIONSHIP_LABEL } from "../../copy/strings";

function Side({
  title,
  items,
  onOpen,
}: {
  title: string;
  items: CitedEvidence[];
  onOpen: (evidenceId: string) => void;
}) {
  return (
    <div className="flex min-w-0 flex-1 flex-col gap-2">
      <h4 className="text-dense font-medium text-fg-muted">{title}</h4>
      <ul className="flex flex-col gap-2">
        {items.map((item) => (
          <li key={item.evidence_id} className="rounded-control border border-border p-2">
            <p className="text-dense font-medium">{item.display}</p>
            <p className="text-meta text-fg-subtle">
              {item.published_on ? item.published_on.slice(0, 10) : "Date not recorded"} ·{" "}
              {RELATIONSHIP_LABEL[item.relationship_type] ?? "Other relation"}
            </p>
            <button
              type="button"
              onClick={() => onOpen(item.evidence_id)}
              aria-label={`Open passage from ${item.display}`}
              className="mt-1 text-dense text-accent underline"
            >
              Open passage
            </button>
          </li>
        ))}
      </ul>
    </div>
  );
}

/** Supporting and contradicting passages side by side, so a disagreement is never hidden. */
export function ConflictPair({
  conflict,
  onOpen,
}: {
  conflict: Conflict;
  onOpen: (evidenceId: string) => void;
}) {
  return (
    <section aria-label="Conflicting sources" className="flex flex-col gap-2">
      <h3 className="text-ui font-medium">Sources disagree</h3>
      <div className="flex flex-col gap-3 sm:flex-row">
        <Side title="Supports the claim" items={conflict.supporting} onOpen={onOpen} />
        <Side
          title="Contradicts the claim"
          items={conflict.contradicting}
          onOpen={onOpen}
        />
      </div>
    </section>
  );
}
