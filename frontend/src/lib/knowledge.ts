import type { InvestigationDetail } from "../api/types";

export interface KnowledgeItem {
  evidenceId: string;
  excerpt: string;
  claims: string[];
}

export interface KnowledgeSource {
  origin: string;
  display: string;
  sourceType: string;
  tier: string | null;
  publishedOn: string | null;
  claimCount: number;
  items: KnowledgeItem[];
}

interface Accumulator {
  origin: string;
  display: string;
  sourceType: string;
  tier: string | null;
  publishedOn: string | null;
  claimIds: Set<string>;
  items: Map<string, KnowledgeItem>;
}

/**
 * Every passage cited by this session's answers, grouped by source. A source and a passage
 * each appear once, however many claims or runs cite them (frontend plan 9.1).
 */
export function deriveKnowledge(details: InvestigationDetail[]): KnowledgeSource[] {
  const bySource = new Map<string, Accumulator>();
  for (const detail of details) {
    for (const claim of detail.claims) {
      for (const cited of claim.evidence) {
        let entry = bySource.get(cited.origin);
        if (!entry) {
          entry = {
            origin: cited.origin,
            display: cited.display,
            sourceType: cited.source_type,
            tier: cited.credibility_tier,
            publishedOn: cited.published_on,
            claimIds: new Set(),
            items: new Map(),
          };
          bySource.set(cited.origin, entry);
        }
        entry.claimIds.add(claim.id);
        const item = entry.items.get(cited.evidence_id) ?? {
          evidenceId: cited.evidence_id,
          excerpt: cited.excerpt,
          claims: [],
        };
        if (!item.claims.includes(claim.text)) item.claims.push(claim.text);
        entry.items.set(cited.evidence_id, item);
      }
    }
  }
  return [...bySource.values()]
    .map(({ claimIds, items, ...source }) => ({
      ...source,
      claimCount: claimIds.size,
      items: [...items.values()],
    }))
    .sort((a, b) => a.display.localeCompare(b.display));
}

/** Filters by publisher or origin, ignoring case and surrounding spaces. */
export function filterKnowledge(
  sources: KnowledgeSource[],
  query: string,
): KnowledgeSource[] {
  const needle = query.trim().toLowerCase();
  if (needle === "") return sources;
  return sources.filter(
    (source) =>
      source.display.toLowerCase().includes(needle) ||
      source.origin.toLowerCase().includes(needle),
  );
}
