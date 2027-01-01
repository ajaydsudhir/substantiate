import { errorMessage } from "../../api/errors";
import { useEvidence } from "../../api/queries";
import { MODALITY_LABEL, SOURCE_TYPE_LABEL, TIER_LABEL } from "../../copy/strings";
import { storedSourceText } from "../../lib/citation";
import { safeHref } from "../../lib/safe-link";
import { Button } from "../../components/ui/Button";
import { ErrorState } from "../../components/ui/ErrorState";
import { Skeleton } from "../../components/ui/Skeleton";
import { CopyCitation } from "../../components/ai/CopyCitation";
import { EvidenceViewer } from "./viewers";
import { SnapshotLink } from "./SnapshotLink";

/**
 * One stored passage with its source. Tier and type describe the source only; the view never
 * says a passage is "verified" (frontend plan 8.3).
 */
export function EvidenceView({
  evidenceId,
  sessionId,
  query,
  onBack,
}: {
  evidenceId: string;
  sessionId: string | null;
  /** The question of the run. Its words are marked in the passage text. */
  query: string | null;
  onBack: () => void;
}) {
  const { data: evidence, error } = useEvidence(evidenceId, sessionId);

  if (error) {
    return (
      <ErrorState title="This passage could not be loaded." detail={errorMessage(error)} />
    );
  }
  if (!evidence) {
    return <Skeleton className="h-40 w-full" />;
  }

  const { source } = evidence;
  const href = safeHref(source.origin);
  const location = [
    evidence.location.page !== null ? `Page ${evidence.location.page}` : null,
    evidence.location.section,
  ]
    .filter(Boolean)
    .join(", ");

  return (
    <article aria-label="Passage" className="flex flex-col gap-3">
      <div>
        <Button variant="ghost" onClick={onBack}>
          Back to claim
        </Button>
      </div>
      <header className="flex flex-col gap-1">
        <h3 className="text-section font-medium">{source.publisher ?? source.origin}</h3>
        <p className="text-dense text-fg-muted">
          {TIER_LABEL[source.credibility_tier ?? "unrated"] ?? "Source not rated"} ·{" "}
          {SOURCE_TYPE_LABEL[source.source_type] ?? "other"}
          {source.published_on ? ` · ${source.published_on.slice(0, 10)}` : ""}
        </p>
        {source.credibility_rationale ? (
          <p className="text-dense text-fg-subtle">{source.credibility_rationale}</p>
        ) : null}
      </header>
      <p className="text-dense text-fg-muted">
        {MODALITY_LABEL[evidence.modality] ?? "Other"}
        {location ? ` · ${location}` : ""} · Extracted by {evidence.extraction_method}
      </p>
      <EvidenceViewer evidence={evidence} sessionId={sessionId} query={query} />
      <div className="flex flex-wrap items-center gap-3">
        {href ? (
          <a
            href={href}
            target="_blank"
            rel="noopener noreferrer"
            className="text-dense text-accent underline"
          >
            Original source
          </a>
        ) : (
          <span className="text-dense text-fg-subtle">{source.origin}</span>
        )}
        <SnapshotLink snapshotUrl={source.snapshot_url} sessionId={sessionId} />
        <CopyCitation text={storedSourceText(source)} />
      </div>
    </article>
  );
}
