import { useState } from "react";
import { useInvestigation } from "../../api/queries";
import { errorMessage } from "../../api/errors";
import type { InvestigationDetail } from "../../api/types";
import { AnswerText } from "../../components/ai/AnswerText";
import { SourcesRow } from "../../components/ai/SourcesRow";
import { conflictOf } from "../../lib/evidence";
import { summarizeActivity, type ActivityRow } from "../../lib/activity";
import { LiveActivity } from "./LiveActivity";
import { StatusLine } from "../../components/ai/StatusLine";
import { Button } from "../../components/ui/Button";
import { ErrorState } from "../../components/ui/ErrorState";
import { Skeleton } from "../../components/ui/Skeleton";
import {
  AGENT_LABEL,
  ANSWER_STATUS,
  RUN_LABEL,
  STAGE_LABEL,
  stageLabel,
} from "../../copy/strings";
import { answerCopyText } from "../../lib/copy-text";
import { formatElapsed } from "../../lib/elapsed";
import { durationText, optionLabels, supportedText } from "../../lib/run-summary";
import { formatUsd } from "../../lib/money";
import { buildSentenceViews } from "../../lib/answer-view";
import { setQueryParams, useQueryParams } from "../../lib/query-params";
import { deriveSources } from "../../lib/sources";
import { isActive, runStateOf, type RunState } from "../../lib/run-state";
import { useNow } from "../../lib/use-now";
import { useLayout } from "../../state/layout";

function costText(detail: InvestigationDetail): string {
  const spent = formatUsd(detail.spent_usd);
  const cap = formatUsd(detail.cost_cap_usd);
  if (!spent) return "Cost not recorded";
  return cap ? `Cost ${spent} of ${cap} cap` : `Cost ${spent} · No cap recorded`;
}

function statusItems(
  detail: InvestigationDetail,
  state: RunState,
  now: number,
  current: ActivityRow | null,
): string[] {
  switch (state) {
    case "running":
      if (current) {
        const agent = AGENT_LABEL[current.agent] ?? current.agent;
        const step = STAGE_LABEL[current.node] ?? current.node;
        return [`${agent} · ${step} · ${formatElapsed(current.startedAt, now)}`];
      }
      return [`${stageLabel(detail.stage)} · ${formatElapsed(detail.created_at, now)}`];
    case "paused":
      return [RUN_LABEL.paused];
    case "failed":
      return [`Failed: ${detail.failure ?? "no reason was recorded"}`];
    case "cancelled":
      return ["Cancelled by a person", costText(detail)];
    case "answered":
      return [
        ANSWER_STATUS[detail.answer_status ?? ""] ?? "Answer status not recorded",
        detail.answer_confidence ? `Confidence: ${detail.answer_confidence}` : "",
        supportedText(detail.supported_claims, detail.total_claims) ?? "",
        durationText(detail.created_at, detail.finished_at) ?? "",
        costText(detail),
      ].filter((item) => item !== "");
    default:
      return [RUN_LABEL.submitting];
  }
}

/** One question with its status, sources, answer, gaps and actions (frontend plan 7.2). */
export function InvestigationItem({ id, sessionId }: { id: string; sessionId: string }) {
  const { data: detail, error } = useInvestigation(id, sessionId);
  const params = useQueryParams();
  const state = runStateOf(detail);
  const now = useNow(isActive(state));
  const [copied, setCopied] = useState<"idle" | "copied" | "failed">("idle");

  const activeClaimId = params.get("i") === id ? params.get("c") : null;

  // Opening evidence shows the panel on every width: the desktop column or the drawer.
  function openPanel(patch: Record<string, string>) {
    setQueryParams({ i: id, e: null, ...patch });
    const layout = useLayout.getState();
    layout.setPanelOpen(true);
    layout.setDrawerPanelOpen(true);
  }

  function selectClaim(claimId: string) {
    openPanel({ c: claimId, panel: "evidence" });
  }

  async function copy(text: string) {
    try {
      await navigator.clipboard.writeText(text);
      setCopied("copied");
    } catch {
      setCopied("failed");
    }
  }

  if (error) {
    return (
      <ErrorState title="This answer could not be loaded." detail={errorMessage(error)} />
    );
  }
  if (!detail) {
    return <Skeleton className="h-24 w-full" />;
  }

  const sources = deriveSources(detail.claims);
  const activity = summarizeActivity(detail.activity);
  const conflicted = detail.claims.find((claim) => conflictOf(claim) !== null) ?? null;
  const text = answerCopyText(detail);
  const chips = optionLabels(detail.options);

  return (
    <article
      aria-label={detail.query}
      className="flex flex-col gap-4 border-b border-border pb-6"
    >
      <header className="flex flex-col gap-2">
        <div className="flex flex-wrap items-start justify-between gap-2">
          <h2 className="text-section font-medium">{detail.query}</h2>
          <Button onClick={() => void copy(detail.query)}>
            {copied === "copied" ? "Copied" : "Copy question"}
          </Button>
        </div>
        {chips.length > 0 ? (
          <ul aria-label="Options used" className="flex flex-wrap gap-1">
            {chips.map((chip) => (
              <li
                key={chip}
                className="rounded-full border border-border px-2 py-0.5 text-dense text-fg-muted"
              >
                {chip}
              </li>
            ))}
          </ul>
        ) : null}
        <time className="text-meta text-fg-subtle" dateTime={detail.created_at}>
          {new Date(detail.created_at).toLocaleTimeString([], {
            hour: "2-digit",
            minute: "2-digit",
          })}
        </time>
      </header>

      <StatusLine items={statusItems(detail, state, now, activity.current)} />
      {state === "running" ? <LiveActivity rows={activity.rows} now={now} /> : null}

      {state === "answered" ? (
        <>
          <SourcesRow sources={sources} onOpen={() => openPanel({ panel: "sources" })} />
          <AnswerText
            sentences={buildSentenceViews(detail)}
            activeClaimId={activeClaimId}
            onSelectClaim={selectClaim}
          />
          {conflicted ? (
            <p
              role="note"
              className="flex flex-wrap items-center gap-2 text-ui text-warning-text"
            >
              Sources disagree on at least one claim.
              <Button onClick={() => selectClaim(conflicted.id)}>Compare sources</Button>
            </p>
          ) : null}
          {detail.gaps.length > 0 ? (
            <section aria-label="Gaps" className="flex flex-col gap-1">
              <h3 className="text-ui font-medium">Not covered by the evidence</h3>
              <ul className="list-disc pl-5 text-ui text-fg-muted">
                {detail.gaps.map((gap, index) => (
                  <li key={index}>{gap}</li>
                ))}
              </ul>
            </section>
          ) : null}
          <p className="text-dense text-fg-subtle">
            Checked {detail.steps} {detail.steps === 1 ? "stage" : "stages"}
          </p>
          <div className="flex flex-wrap items-center gap-2">
            <Button onClick={() => void copy(text)}>Copy</Button>
            <Button
              onClick={() =>
                setQueryParams({ view: "report", i: id, c: null, panel: null })
              }
            >
              Report
            </Button>
            <span role="status" className="text-dense text-fg-muted">
              {copied === "copied" ? "Copied" : copied === "failed" ? "Copy failed" : ""}
            </span>
          </div>
        </>
      ) : null}
    </article>
  );
}
