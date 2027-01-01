import type { AnswerClaim, InvestigationDetail } from "../api/types";

/**
 * Plain text for the Copy action: the answer with claim numbers, then the sources. Never HTML
 * (frontend plan 7.3). Claim numbers follow the order each claim first appears in the answer.
 */
export function answerCopyText(detail: InvestigationDetail): string {
  const known = new Set(detail.claims.map((claim) => claim.id));
  const numbers = new Map<string, number>();
  const sentences = detail.sentences.map((sentence) => {
    // A sentence with no known claim gets no number, as on the page.
    if (!known.has(sentence.claim_id)) return sentence.text;
    if (!numbers.has(sentence.claim_id)) numbers.set(sentence.claim_id, numbers.size + 1);
    return `${sentence.text} [${numbers.get(sentence.claim_id)}]`;
  });
  const sources = new Set<string>();
  for (const claim of detail.claims) {
    for (const evidence of claim.evidence) sources.add(evidence.display);
  }
  const lines = [sentences.join(" ")];
  if (sources.size > 0)
    lines.push("", "Sources:", ...[...sources].map((source) => `- ${source}`));
  return lines.join("\n");
}

/** Plain text for one claim: its text, then the sources cited for it. Never HTML. */
export function claimCopyText(claim: AnswerClaim): string {
  const lines = [claim.text];
  const sources = [...new Set(claim.evidence.map((evidence) => evidence.display))];
  if (sources.length > 0)
    lines.push("", "Sources:", ...sources.map((source) => `- ${source}`));
  return lines.join("\n");
}
