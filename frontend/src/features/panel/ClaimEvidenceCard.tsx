import { useState } from "react";
import type { AnswerClaim } from "../../api/types";
import { HUMAN_CONFIRMED_LABEL, RELATIONSHIP_LABEL, TIER_LABEL } from "../../copy/strings";
import { citedSourceText } from "../../lib/citation";
import { claimCopyText } from "../../lib/copy-text";
import { conflictOf, relationCounts } from "../../lib/evidence";
import { safeHref } from "../../lib/safe-link";
import { ClaimStatus } from "../../components/ai/ClaimStatus";
import { Button } from "../../components/ui/Button";
import { ConflictPair } from "./ConflictPair";
import { CopyCitation } from "../../components/ai/CopyCitation";

/** A claim, its verification status, relation counts, any conflict, and each cited passage. */
export function ClaimEvidenceCard({
  claim,
  onOpenEvidence,
}: {
  claim: AnswerClaim;
  onOpenEvidence: (evidenceId: string) => void;
}) {
  const counts = relationCounts(claim.evidence);
  const conflict = conflictOf(claim);

  return (
    <section aria-label="Claim evidence" className="flex flex-col gap-3">
      <div className="flex flex-col gap-1">
        {claim.human_confirmed ? (
          <p className="text-dense font-medium text-fg">{HUMAN_CONFIRMED_LABEL}</p>
        ) : (
          <ClaimStatus status={claim.verification_status} />
        )}
        <div className="flex flex-wrap items-start justify-between gap-2">
          <p className="text-ui text-fg">{claim.text}</p>
          <CopyClaim text={claimCopyText(claim)} />
        </div>
        <p className="text-dense text-fg-muted">
          {counts.supporting} supporting · {counts.partial} partial · {counts.contradicting}{" "}
          contradicting · {counts.insufficient} insufficient
        </p>
      </div>

      {conflict ? <ConflictPair conflict={conflict} onOpen={onOpenEvidence} /> : null}

      {claim.evidence.length === 0 ? (
        <p className="text-ui text-fg-muted">No passage is cited for this claim.</p>
      ) : (
        <ul className="flex flex-col gap-3">
          {claim.evidence.map((item) => {
            const href = safeHref(item.origin);
            return (
              <li
                key={item.evidence_id}
                className="rounded-control border border-border p-3"
              >
                <p className="text-meta text-fg-subtle">
                  {item.display}
                  {` · ${TIER_LABEL[item.credibility_tier ?? "unrated"] ?? "Source not rated"}`}
                  {item.published_on ? ` · ${item.published_on}` : ""}
                </p>
                {item.credibility_rationale ? (
                  <p className="text-dense text-fg-subtle">{item.credibility_rationale}</p>
                ) : null}
                <blockquote className="mt-1 border-l-2 border-border-strong pl-3 text-ui text-fg">
                  {item.excerpt}
                </blockquote>
                <p className="mt-2 text-dense text-fg-muted">
                  {RELATIONSHIP_LABEL[item.relationship_type] ?? "Other relation"}
                  {item.explanation ? `: ${item.explanation}` : ""}
                </p>
                <div className="mt-2 flex flex-wrap items-center gap-3">
                  <button
                    type="button"
                    onClick={() => onOpenEvidence(item.evidence_id)}
                    aria-label={`Open passage from ${item.display}`}
                    className="text-dense text-accent underline"
                  >
                    Open passage
                  </button>
                  {href ? (
                    <a
                      href={href}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="text-dense text-accent underline"
                    >
                      Original source
                    </a>
                  ) : (
                    <span className="text-dense text-fg-subtle">{item.origin}</span>
                  )}
                  <CopyCitation text={citedSourceText(item)} />
                </div>
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );
}

/** Copies the claim and its sources. The result is announced in a status region. */
function CopyClaim({ text }: { text: string }) {
  const [state, setState] = useState<"idle" | "copied" | "failed">("idle");
  async function copy() {
    try {
      await navigator.clipboard.writeText(text);
      setState("copied");
    } catch {
      setState("failed");
    }
  }
  return (
    <span className="flex items-center gap-2">
      <Button onClick={() => void copy()}>Copy claim</Button>
      <span role="status" className="text-dense text-fg-muted">
        {state === "copied" ? "Copied" : state === "failed" ? "Copy failed" : ""}
      </span>
    </span>
  );
}
