import { ClaimEvidenceCard } from "./ClaimEvidenceCard";
import { EvidenceView } from "./EvidenceView";
import { useInvestigation } from "../../api/queries";
import { EmptyState } from "../../components/ui/EmptyState";
import { TabsContent, TabsList, TabsRoot, TabsTrigger } from "../../components/ui/Tabs";
import { setQueryParams, useQueryParams } from "../../lib/query-params";
import { deriveSources } from "../../lib/sources";

const TABS = ["evidence", "sources", "activity", "review"] as const;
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
          <TabsTrigger value="activity">Activity</TabsTrigger>
          <TabsTrigger value="review">Review</TabsTrigger>
        </TabsList>

        <TabsContent value="evidence">
          {evidenceId ? (
            <EvidenceView
              evidenceId={evidenceId}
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

        <TabsContent value="activity">
          <EmptyState message="Step-by-step details are not available yet." />
        </TabsContent>

        <TabsContent value="review">
          {detail?.status === "awaiting_review" ? (
            <EmptyState message="This run is waiting for your decision. Review is not available yet." />
          ) : (
            <EmptyState message="Nothing is waiting for a decision." />
          )}
        </TabsContent>
      </TabsRoot>
    </div>
  );
}
