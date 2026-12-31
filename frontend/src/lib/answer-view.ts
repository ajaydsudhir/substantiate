import type { InvestigationDetail } from "../api/types";

export interface SentenceView {
  text: string;
  marker: {
    number: number;
    claimId: string;
    claimText: string;
    status: string;
    humanConfirmed: boolean;
  } | null;
}

/**
 * Pairs each answer sentence with its claim. Claims are numbered in the order they first
 * appear, the same order the Copy action uses. A sentence with no known claim has no marker.
 */
export function buildSentenceViews(detail: InvestigationDetail): SentenceView[] {
  const claims = new Map(detail.claims.map((claim) => [claim.id, claim]));
  const numbers = new Map<string, number>();
  return detail.sentences.map((sentence) => {
    const claim = claims.get(sentence.claim_id);
    if (!claim) return { text: sentence.text, marker: null };
    let number = numbers.get(claim.id);
    if (number === undefined) {
      number = numbers.size + 1;
      numbers.set(claim.id, number);
    }
    return {
      text: sentence.text,
      marker: {
        number,
        claimId: claim.id,
        claimText: claim.text,
        status: claim.verification_status,
        humanConfirmed: claim.human_confirmed,
      },
    };
  });
}
