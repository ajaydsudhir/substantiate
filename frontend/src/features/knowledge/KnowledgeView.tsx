import { useState } from "react";
import { useQueries } from "@tanstack/react-query";
import { apiFetch } from "../../api/client";
import type { InvestigationDetail } from "../../api/types";
import { Input } from "../../components/ui/Input";
import { EmptyState } from "../../components/ui/EmptyState";
import { Skeleton } from "../../components/ui/Skeleton";
import { TIER_LABEL } from "../../copy/strings";
import {
  deriveKnowledge,
  filterKnowledge,
  type KnowledgeSource,
} from "../../lib/knowledge";
import { setQueryParams } from "../../lib/query-params";
import { RetrievalInspector } from "./RetrievalInspector";
import { SourceInspector } from "./SourceInspector";

/**
 * This session's sources and passages, grouped by source. Loaded as a lazy chunk from the
 * right panel. Collections and the Knowledge Center are gated (frontend plan 6.4).
 */
export default function KnowledgeView({
  sessionId,
  investigationIds,
}: {
  sessionId: string;
  investigationIds: string[];
}) {
  const results = useQueries({
    queries: investigationIds.map((id) => ({
      queryKey: ["investigation", id],
      queryFn: () =>
        apiFetch<InvestigationDetail>(`/v1/investigations/${id}`, { sessionId }),
      retry: false,
    })),
  });
  const [search, setSearch] = useState("");
  const [selected, setSelected] = useState<string | null>(null);

  if (investigationIds.length === 0) {
    return <EmptyState message="This session has no answers yet." />;
  }
  if (results.some((result) => result.isPending)) {
    return <Skeleton className="h-40 w-full" />;
  }

  const details = results.flatMap((result) => (result.data ? [result.data] : []));
  const sources = deriveKnowledge(details);
  const chosen: KnowledgeSource | null =
    sources.find((source) => source.origin === selected) ?? null;

  if (chosen) {
    return (
      <SourceInspector
        source={chosen}
        onBack={() => setSelected(null)}
        onOpenPassage={(evidenceId) => setQueryParams({ e: evidenceId, panel: "evidence" })}
      />
    );
  }

  const visible = filterKnowledge(sources, search);

  return (
    <div className="flex flex-col gap-4">
      <Input
        type="search"
        aria-label="Search sources"
        placeholder="Search sources"
        value={search}
        onChange={(event) => setSearch(event.target.value)}
      />
      {sources.length === 0 ? (
        <EmptyState message="No source is cited in this session yet." />
      ) : visible.length === 0 ? (
        <EmptyState message="No source matches this search." />
      ) : (
        <ul className="flex flex-col gap-2">
          {visible.map((source) => (
            <li
              key={source.origin}
              className="rounded-control border border-border p-3 text-ui"
            >
              <p className="font-medium">{source.display}</p>
              <p className="text-dense text-fg-muted">
                {source.sourceType.replace(/_/g, " ")} ·{" "}
                {TIER_LABEL[source.tier ?? "unrated"] ?? "Source not rated"} · supports{" "}
                {source.claimCount} {source.claimCount === 1 ? "claim" : "claims"}
              </p>
              <button
                type="button"
                onClick={() => setSelected(source.origin)}
                aria-label={`Open source ${source.display}`}
                className="mt-1 text-dense text-accent underline"
              >
                Open source
              </button>
            </li>
          ))}
        </ul>
      )}
      <section aria-label="Advanced" className="flex flex-col gap-2">
        <h3 className="text-ui font-medium">Advanced: run steps</h3>
        <p className="text-dense text-fg-muted">
          The steps each run took, in order, with the values each step recorded.
        </p>
        {details.map((detail) => (
          <RetrievalInspector
            key={detail.id}
            investigationId={detail.id}
            sessionId={sessionId}
            query={detail.query}
          />
        ))}
      </section>
    </div>
  );
}
