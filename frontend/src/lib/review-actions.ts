import type { DecisionAction, ReviewOut } from "../api/types";

/** The API accepts at most this many actions in one decision (DecisionIn.actions). */
export const MAX_ACTIONS = 10;

export type CandidateChoice = "select" | "drop";
export type ClaimAction = { type: "confirm" } | { type: "search"; hint: string | null };

/**
 * Builds the decision from the person's choices. Choices are limited to the candidates the
 * system found: nothing can add evidence. A claim-level action (confirm or search) replaces the
 * candidate choices, so one decision never mixes both. Returns [] when there is nothing to send.
 */
export function decisionActions(
  review: ReviewOut,
  choices: Record<string, CandidateChoice>,
  claimAction: ClaimAction | null,
): DecisionAction[] {
  const claimId = review.claim_id;
  if (claimId === null) return [];
  if (claimAction) {
    if (claimAction.type === "confirm") return [{ type: "confirm", claim_id: claimId }];
    const hint = claimAction.hint?.trim() ?? "";
    return [{ type: "search", claim_id: claimId, hint: hint === "" ? null : hint }];
  }
  return review.candidates
    .filter((candidate) => choices[candidate.evidence_id] !== undefined)
    .map((candidate) => ({
      type: choices[candidate.evidence_id] as CandidateChoice,
      claim_id: claimId,
      evidence_id: candidate.evidence_id,
    }));
}
