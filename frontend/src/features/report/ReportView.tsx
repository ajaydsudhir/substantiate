import { useState } from "react";
import { apiFetchBlob } from "../../api/client";
import { errorMessage } from "../../api/errors";
import { useInvestigation } from "../../api/queries";
import { AnswerText } from "../../components/ai/AnswerText";
import { Button } from "../../components/ui/Button";
import { EmptyState } from "../../components/ui/EmptyState";
import { ErrorState } from "../../components/ui/ErrorState";
import { Skeleton } from "../../components/ui/Skeleton";
import { ANSWER_STATUS, TIER_LABEL } from "../../copy/strings";
import { conflictOf } from "../../lib/evidence";
import { formatUsd } from "../../lib/money";
import { buildSentenceViews } from "../../lib/answer-view";
import { saveBlob } from "../../lib/download";
import { safeHref } from "../../lib/safe-link";
import { setQueryParams } from "../../lib/query-params";
import { deriveSources } from "../../lib/sources";
import { useLayout } from "../../state/layout";

type ExportState = "idle" | "busy" | "failed";

const EMPTY = "None recorded";

/**
 * A finished investigation as a report: a view of stored data, not generated text (frontend
 * plan 9.2). Every sentence links to its claim. Prints to A4 with only the report (print CSS).
 */
export function ReportView({
  investigationId,
  sessionId,
  sessionTitle,
  onBack,
}: {
  investigationId: string;
  sessionId: string;
  sessionTitle: string;
  onBack: () => void;
}) {
  const { data: detail, error } = useInvestigation(investigationId, sessionId);
  const [exporting, setExporting] = useState<ExportState>("idle");

  if (error)
    return (
      <ErrorState title="The report could not be loaded." detail={errorMessage(error)} />
    );
  if (!detail) return <Skeleton className="h-64 w-full" />;

  const backButton = (
    <div className="print:hidden">
      <Button variant="ghost" onClick={onBack}>
        Back to conversation
      </Button>
    </div>
  );

  if (detail.status !== "answered") {
    return (
      <div className="flex flex-col gap-4">
        {backButton}
        <EmptyState message="The report is available when the answer is finished." />
      </div>
    );
  }

  const sources = deriveSources(detail.claims);
  // The date is on each cited passage, not on the source summary.
  const dateOf = (origin: string) =>
    detail.claims.flatMap((claim) => claim.evidence).find((item) => item.origin === origin)
      ?.published_on ?? null;
  const conflicts = detail.claims.flatMap((claim) => {
    const conflict = conflictOf(claim);
    return conflict ? [{ claim, conflict }] : [];
  });

  async function exportAs(format: "json" | "markdown") {
    setExporting("busy");
    try {
      const blob = await apiFetchBlob(
        `/v1/investigations/${investigationId}/export?format=${format}`,
        sessionId,
      );
      const extension = format === "markdown" ? "md" : "json";
      saveBlob(blob, `investigation-${investigationId}.${extension}`);
      setExporting("idle");
    } catch {
      setExporting("failed");
    }
  }

  function openClaim(claimId: string) {
    setQueryParams({ view: null, c: claimId, panel: "evidence" });
    const layout = useLayout.getState();
    layout.setPanelOpen(true);
    layout.setDrawerPanelOpen(true);
  }

  const cost = formatUsd(detail.spent_usd);

  return (
    <article id="report-print" aria-label="Report" className="flex flex-col gap-6 pb-8">
      {backButton}
      <header className="flex flex-col gap-2">
        <h2 className="text-report font-medium">{detail.query}</h2>
        <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 text-dense">
          <dt className="text-fg-muted">Created</dt>
          <dd>{new Date(detail.created_at).toLocaleString()}</dd>
          <dt className="text-fg-muted">Conversation</dt>
          <dd>{sessionTitle}</dd>
          <dt className="text-fg-muted">Linked sources</dt>
          <dd>{sources.length}</dd>
          <dt className="text-fg-muted">Linked claims</dt>
          <dd>{detail.claims.length}</dd>
        </dl>
      </header>

      <section aria-label="Conclusion" className="flex flex-col gap-1">
        <h3 className="text-section font-medium">Conclusion</h3>
        <p className="text-ui">
          {ANSWER_STATUS[detail.answer_status ?? ""] ?? "Answer status not recorded"}
          {detail.answer_confidence ? ` · Confidence: ${detail.answer_confidence}` : ""}
        </p>
        <p className="text-dense text-fg-muted">
          {cost ? `Cost ${cost}` : "Cost not recorded"}
        </p>
      </section>

      <section aria-label="Findings" className="flex flex-col gap-2">
        <h3 className="text-section font-medium">Findings</h3>
        <AnswerText
          sentences={buildSentenceViews(detail)}
          activeClaimId={null}
          onSelectClaim={openClaim}
        />
      </section>

      <section aria-label="Evidence bibliography" className="flex flex-col gap-2">
        <h3 className="text-section font-medium">Evidence bibliography</h3>
        {sources.length === 0 ? (
          <p className="text-ui text-fg-muted">{EMPTY}</p>
        ) : (
          <ol className="flex flex-col gap-2 text-dense">
            {sources.map((source) => {
              const href = safeHref(source.key);
              return (
                <li key={source.key}>
                  <span className="font-medium">{source.display}</span>
                  {" · "}
                  {TIER_LABEL[source.tier ?? "unrated"] ?? "Source not rated"}
                  {" · "}
                  {source.sourceType.replace(/_/g, " ")}
                  {" · "}
                  {dateOf(source.key)?.slice(0, 10) ?? "Date not recorded"}
                  {" · "}
                  {href ? (
                    <a
                      href={href}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="underline"
                    >
                      {source.key}
                    </a>
                  ) : (
                    source.key
                  )}
                </li>
              );
            })}
          </ol>
        )}
      </section>

      <section aria-label="Contradictions" className="flex flex-col gap-2">
        <h3 className="text-section font-medium">Contradictions</h3>
        {conflicts.length === 0 ? (
          <p className="text-ui text-fg-muted">{EMPTY}</p>
        ) : (
          conflicts.map(({ claim, conflict }) => (
            <div key={claim.id} className="text-dense">
              <p className="font-medium">{claim.text}</p>
              <p>
                Supported by: {conflict.supporting.map((item) => item.display).join("; ")}
              </p>
              <p>
                Contradicted by:{" "}
                {conflict.contradicting.map((item) => item.display).join("; ")}
              </p>
            </div>
          ))
        )}
      </section>

      <section aria-label="Gaps and limitations" className="flex flex-col gap-2">
        <h3 className="text-section font-medium">Gaps and limitations</h3>
        {detail.gaps.length === 0 ? (
          <p className="text-ui text-fg-muted">{EMPTY}</p>
        ) : (
          <ul className="list-disc pl-5 text-ui">
            {detail.gaps.map((gap, index) => (
              <li key={index}>{gap}</li>
            ))}
          </ul>
        )}
      </section>

      <section
        aria-label="Export"
        className="flex flex-wrap items-center gap-2 print:hidden"
      >
        <Button onClick={() => void exportAs("markdown")} disabled={exporting === "busy"}>
          Export Markdown
        </Button>
        <Button onClick={() => void exportAs("json")} disabled={exporting === "busy"}>
          Export JSON
        </Button>
        <span role="status" className="text-dense text-fg-muted">
          {exporting === "busy"
            ? "Preparing the export"
            : exporting === "failed"
              ? "Export failed"
              : ""}
        </span>
      </section>
    </article>
  );
}
