import type { AnswerClaim } from "../api/types";

export interface SourceSummary {
  /** The origin is unique per source, so it is the key. */
  key: string;
  display: string;
  sourceType: string;
  tier: string | null;
  claimCount: number;
}

/** Distinct sources cited by an answer, in the order they first appear. */
export function deriveSources(claims: AnswerClaim[]): SourceSummary[] {
  const sources = new Map<string, SourceSummary & { claimIds: Set<string> }>();
  for (const claim of claims) {
    for (const evidence of claim.evidence) {
      const existing = sources.get(evidence.origin);
      if (existing) {
        existing.claimIds.add(claim.id);
      } else {
        sources.set(evidence.origin, {
          key: evidence.origin,
          display: evidence.display,
          sourceType: evidence.source_type,
          tier: evidence.credibility_tier,
          claimCount: 0,
          claimIds: new Set([claim.id]),
        });
      }
    }
  }
  return [...sources.values()].map(({ claimIds, ...source }) => ({
    ...source,
    claimCount: claimIds.size,
  }));
}
