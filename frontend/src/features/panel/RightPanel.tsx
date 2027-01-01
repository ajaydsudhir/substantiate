import { lazy, Suspense } from "react";
import { ActivityTimeline } from "./ActivityTimeline";
import { ClaimEvidenceCard } from "./ClaimEvidenceCard";
import { ReviewPanel } from "./ReviewPanel";
import { runStateOf } from "../../lib/run-state";
import { EvidenceView } from "./EvidenceView";
import { useInvestigation } from "../../api/queries";
import { EmptyState } from "../../components/ui/EmptyState";
import { TabsContent, TabsList, TabsRoot, TabsTrigger } from "../../components/ui/Tabs";
import { setQueryParams, useQueryParams } from "../../lib/query-params";
import { deriveSources } from "../../lib/sources";
import { Skeleton } from "../../components/ui/Skeleton";
import { useWorkspace, type SessionEntry } from "../../state/workspace";

// The knowledge view is a separate chunk, loaded only when its tab opens (frontend plan 9.1).
const KnowledgeView = lazy(() => import("../knowledge/KnowledgeView"));
const NO_INVESTIGATIONS: string[] = [];

function investigationsOf(sessions: SessionEntry[], sessionId: string | null): string[] {
  return (
    sessions.find((session) => session.id === sessionId)?.investigationIds ??
    NO_INVESTIGATIONS
  );
}

const TABS = ["evidence", "sources", "knowledge", "activity", "review"] as const;
type PanelTab = (typeof TABS)[number];

function asTab(value: string | null): PanelTab {
  return TABS.find((tab) => tab === value) ?? "evidence";
}

/**
 * Right panel: Evidence, Sources, Activity and Review. The URL holds the tab (`panel`), the
 * claim (`c`) and an open passage (`e`).
 */
export function RightPanel({
  investigationId,
  sessionId,
}: {
  investigationId: string | null;
  sessionId: string | null;
}) {
  const params = useQueryParams();
  const tab = asTab(params.get("panel"));
  const { data: detail } = useInvestigation(investigationId, sessionId);
  const claim = detail?.claims.find((item) => item.id === params.get("c")) ?? null;
  const evidenceId = params.get("e");
  const investigationIds = useWorkspace((state) =>
    investigationsOf(state.sessions, sessionId),
  );
  const sources = detail ? deriveSources(detail.claims) : [];

  return (
    <div className="flex h-full flex-col overflow-y-auto p-4">
      <TabsRoot
        value={tab}
        onValueChange={(value) => setQueryParams({ panel: value, e: null })}
      >
        <TabsList label="Evidence panel">
          <TabsTrigger value="evidence">Evidence</TabsTrigger>
          <TabsTrigger value="sources">Sources</TabsTrigger>
          <TabsTrigger value="knowledge">Knowledge</TabsTrigger>
          <TabsTrigger value="activity">Activity</TabsTrigger>
          <TabsTrigger value="review">Review</TabsTrigger>
        </TabsList>

        <TabsContent value="evidence">
          {evidenceId ? (
            <EvidenceView
              evidenceId={evidenceId}
              sessionId={sessionId}
              query={detail?.query ?? null}
              onBack={() => setQueryParams({ e: null })}
            />
          ) : claim ? (
            <ClaimEvidenceCard
              claim={claim}
              onOpenEvidence={(id) => setQueryParams({ e: id })}
            />
          ) : (
            <EmptyState message="Select a claim marker in an answer to see its passages." />
          )}
        </TabsContent>

        <TabsContent value="sources">
          {sources.length === 0 ? (
            <EmptyState message="This answer cites no sources." />
          ) : (
            <ul className="flex flex-col gap-2">
              {sources.map((source) => (
                <li
                  key={source.key}
                  className="rounded-control border border-border p-3 text-ui"
                >
                  <p className="font-medium">{source.display}</p>
                  <p className="text-dense text-fg-muted">
                    {source.sourceType.replace(/_/g, " ")} · {source.tier ?? "unrated"} ·
                    supports {source.claimCount}{" "}
                    {source.claimCount === 1 ? "claim" : "claims"}
                  </p>
                </li>
              ))}
            </ul>
          )}
        </TabsContent>

        <TabsContent value="knowledge">
          {sessionId ? (
            <Suspense fallback={<Skeleton className="h-40 w-full" />}>
              <KnowledgeView sessionId={sessionId} investigationIds={investigationIds} />
            </Suspense>
          ) : (
            <EmptyState message="Knowledge is shown for a session." />
          )}
        </TabsContent>

        <TabsContent value="activity">
          {investigationId && sessionId ? (
            <ActivityTimeline
              investigationId={investigationId}
              sessionId={sessionId}
              state={runStateOf(detail)}
              failure={detail?.failure ?? null}
            />
          ) : (
            <EmptyState message="Select an answer to see its steps." />
          )}
        </TabsContent>

        <TabsContent value="review">
          {investigationId && sessionId ? (
            <ReviewPanel
              investigationId={investigationId}
              sessionId={sessionId}
              waiting={detail?.status === "awaiting_review"}
            />
          ) : (
            <EmptyState message="Select an answer to see its decisions." />
          )}
        </TabsContent>
      </TabsRoot>
    </div>
  );
}
