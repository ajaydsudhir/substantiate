import { useEvidence } from "../../api/queries";
import { Button } from "../../components/ui/Button";
import { TIER_LABEL } from "../../copy/strings";
import type { KnowledgeSource } from "../../lib/knowledge";
import { safeHref } from "../../lib/safe-link";

/** Everything this session holds about one source. Opens from any source row (frontend plan 9.1). */
export function SourceInspector({
  source,
  onBack,
  onOpenPassage,
}: {
  source: KnowledgeSource;
  onBack: () => void;
  onOpenPassage: (evidenceId: string) => void;
}) {
  // The rationale is on the source record, so one passage fetch supplies it.
  const { data: sample } = useEvidence(source.items[0]?.evidenceId ?? null);
  const href = safeHref(source.origin);

  return (
    <section aria-label="Source inspector" className="flex flex-col gap-3">
      <div>
        <Button variant="ghost" onClick={onBack}>
          Back to sources
        </Button>
      </div>
      <header className="flex flex-col gap-1">
        <h3 className="text-section font-medium">{source.display}</h3>
        {href ? (
          <a
            href={href}
            target="_blank"
            rel="noopener noreferrer"
            className="text-dense text-accent underline"
          >
            {source.origin}
          </a>
        ) : (
          <span className="text-dense text-fg-subtle">{source.origin}</span>
        )}
      </header>
      <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 text-dense">
        <dt className="text-fg-muted">Type</dt>
        <dd>{source.sourceType.replace(/_/g, " ")}</dd>
        <dt className="text-fg-muted">Tier</dt>
        <dd>{TIER_LABEL[source.tier ?? "unrated"] ?? "Source not rated"}</dd>
        {sample?.source.credibility_rationale ? (
          <>
            <dt className="text-fg-muted">Rationale</dt>
            <dd>{sample.source.credibility_rationale}</dd>
          </>
        ) : null}
        <dt className="text-fg-muted">Date</dt>
        <dd>{source.publishedOn ? source.publishedOn.slice(0, 10) : "Not recorded"}</dd>
        <dt className="text-fg-muted">Claims</dt>
        <dd>{source.claimCount}</dd>
      </dl>
      <ul className="flex flex-col gap-3">
        {source.items.map((item, index) => (
          <li key={item.evidenceId} className="rounded-control border border-border p-3">
            <blockquote className="border-l-2 border-border-strong pl-3 text-ui">
              {item.excerpt}
            </blockquote>
            <p className="mt-2 text-dense text-fg-muted">
              Supports: {item.claims.join(" / ")}
            </p>
            <button
              type="button"
              onClick={() => onOpenPassage(item.evidenceId)}
              aria-label={`Open passage ${index + 1} from ${source.display}`}
              className="mt-1 text-dense text-accent underline"
            >
              Open passage
            </button>
          </li>
        ))}
      </ul>
    </section>
  );
}
