import type { AnswerClaim, CitedEvidence } from "../api/types";

export interface RelationCounts {
  supporting: number;
  partial: number;
  contradicting: number;
  insufficient: number;
}

/** Counts of each relation for one claim (frontend plan 8.2). */
export function relationCounts(evidence: CitedEvidence[]): RelationCounts {
  const counts: RelationCounts = {
    supporting: 0,
    partial: 0,
    contradicting: 0,
    insufficient: 0,
  };
  for (const item of evidence) {
    if (item.relationship_type === "supports") counts.supporting += 1;
    else if (item.relationship_type === "partially_supports") counts.partial += 1;
    else if (item.relationship_type === "contradicts") counts.contradicting += 1;
    else if (item.relationship_type === "insufficient_information")
      counts.insufficient += 1;
  }
  return counts;
}

export interface Conflict {
  supporting: CitedEvidence[];
  contradicting: CitedEvidence[];
}

/**
 * A claim is in conflict when some passage contradicts it and another passage supports it.
 * A conflict is shown beside the answer, never hidden behind it (frontend plan 8.4).
 */
export function conflictOf(claim: AnswerClaim): Conflict | null {
  const contradicting = claim.evidence.filter(
    (item) => item.relationship_type === "contradicts",
  );
  const supporting = claim.evidence.filter(
    (item) =>
      item.relationship_type === "supports" ||
      item.relationship_type === "partially_supports",
  );
  if (contradicting.length === 0 || supporting.length === 0) return null;
  return { supporting, contradicting };
}
