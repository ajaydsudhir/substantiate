import { useState } from "react";
import { ApiError } from "../../api/client";
import { useDecide, useReview } from "../../api/queries";
import type { ProviderKeysIn } from "../../api/types";
import { errorMessage } from "../../api/errors";
import { ApprovalCard } from "../../components/ai/ApprovalCard";
import { Button } from "../../components/ui/Button";
import { EmptyState } from "../../components/ui/EmptyState";
import { ErrorState } from "../../components/ui/ErrorState";
import { Input } from "../../components/ui/Input";
import { Skeleton } from "../../components/ui/Skeleton";
import { keysIfSet } from "../../lib/ask-body";
import { PROVIDER_FIELDS } from "../../lib/provider-keys";
import {
  decisionActions,
  MAX_ACTIONS,
  type CandidateChoice,
} from "../../lib/review-actions";
import { useCredentials } from "../../state/credentials";

type ClaimMode = "none" | "confirm" | "search";

/**
 * The decision a waiting run asks for. The person chooses among the passages the system found,
 * confirms the claim, or asks for more search. Nothing is sent until "Send decisions" (11.2).
 */
export function ReviewPanel({
  investigationId,
  sessionId,
  waiting,
}: {
  investigationId: string;
  sessionId: string;
  waiting: boolean;
}) {
  const { data: review, error, isPending } = useReview(investigationId, sessionId, waiting);
  const decide = useDecide();
  const keys = useCredentials((state) => state.providerKeys);
  // Keys typed for a refused resume. Sent with that decision only, never stored.
  const [typed, setTyped] = useState<ProviderKeysIn>({});
  const needed = decide.error instanceof ApiError ? decide.error.missingKeys : [];
  const askFor = PROVIDER_FIELDS.filter((field) =>
    needed.includes(field.key.toUpperCase()),
  );
  const [choices, setChoices] = useState<Record<string, CandidateChoice>>({});
  const [claimMode, setClaimMode] = useState<ClaimMode>("none");
  const [hint, setHint] = useState("");

  if (!waiting) return <EmptyState message="Nothing is waiting for a decision." />;
  if (error)
    return (
      <ErrorState title="The decision could not be loaded." detail={errorMessage(error)} />
    );
  if (isPending || !review) return <Skeleton className="h-40 w-full" />;

  const claimAction =
    claimMode === "confirm"
      ? ({ type: "confirm" } as const)
      : claimMode === "search"
        ? ({ type: "search", hint } as const)
        : null;
  const actions = decisionActions(review, choices, claimAction);
  const tooMany = actions.length > MAX_ACTIONS;

  function choose(evidenceId: string, choice: CandidateChoice) {
    setClaimMode("none");
    setChoices((current) => {
      const next = { ...current };
      if (next[evidenceId] === choice) delete next[evidenceId];
      else next[evidenceId] = choice;
      return next;
    });
  }

  function chooseClaim(mode: Exclude<ClaimMode, "none">) {
    setChoices({});
    setClaimMode((current) => (current === mode ? "none" : mode));
  }

  function send() {
    const setKeys = keysIfSet({ ...keys, ...typed });
    decide.mutate(
      {
        investigationId,
        sessionId,
        body: setKeys ? { actions, keys: setKeys } : { actions },
      },
      {
        onSuccess: () => {
          setChoices({});
          setClaimMode("none");
          setHint("");
          setTyped({});
        },
      },
    );
  }

  return (
    <div className="flex flex-col gap-4">
      <header className="flex flex-col gap-1">
        <h3 className="text-ui font-medium">Waiting for your decision</h3>
        <p className="text-dense text-fg-muted">Reason from the system: {review.reason}</p>
        {review.claim_text ? <p className="text-ui text-fg">{review.claim_text}</p> : null}
        <p className="text-dense text-fg-muted">
          You choose from the passages the system found. You cannot add new ones.
        </p>
      </header>

      {review.candidates.map((candidate, index) => {
        const choice = choices[candidate.evidence_id];
        const label = candidate.origin ?? "Origin not recorded";
        return (
          <ApprovalCard
            key={candidate.evidence_id}
            requested={`Passage ${index + 1}: use or drop`}
            target={`${label}: ${candidate.excerpt}`}
            consequence={
              choice === "select"
                ? "This passage is used for the claim."
                : choice === "drop"
                  ? "This passage is not used for the claim."
                  : "No change until you send."
            }
          >
            <Button
              aria-pressed={choice === "select"}
              aria-label={`Use passage ${index + 1}`}
              onClick={() => choose(candidate.evidence_id, "select")}
            >
              Use
            </Button>
            <Button
              aria-pressed={choice === "drop"}
              aria-label={`Drop passage ${index + 1}`}
              onClick={() => choose(candidate.evidence_id, "drop")}
            >
              Drop
            </Button>
          </ApprovalCard>
        );
      })}

      <ApprovalCard
        requested="Confirm the claim"
        target={review.claim_text ?? "This claim"}
        consequence="The claim stays as it is, and no passage is added or removed."
      >
        <Button
          aria-pressed={claimMode === "confirm"}
          onClick={() => chooseClaim("confirm")}
        >
          Confirm
        </Button>
      </ApprovalCard>

      <ApprovalCard
        requested="Ask for more search"
        target={review.claim_text ?? "This claim"}
        consequence="The system searches again for this claim. This can call models and cost more."
      >
        <Input
          aria-label="Search hint, optional"
          placeholder="Hint, optional"
          maxLength={200}
          value={hint}
          onChange={(event) => setHint(event.target.value)}
        />
        <Button aria-pressed={claimMode === "search"} onClick={() => chooseClaim("search")}>
          Ask for more search
        </Button>
      </ApprovalCard>

      {askFor.length > 0 ? (
        <fieldset className="flex flex-col gap-2">
          <legend className="text-ui font-medium">Keys this resume needs</legend>
          <p className="text-dense text-fg-muted">
            Used for this decision only. Not stored.
          </p>
          {askFor.map((field) => (
            <Input
              key={field.key}
              type="password"
              autoComplete="off"
              aria-label={field.label}
              placeholder={field.label}
              value={typed[field.key] ?? ""}
              onChange={(event) => setTyped({ ...typed, [field.key]: event.target.value })}
            />
          ))}
        </fieldset>
      ) : null}

      <div className="flex flex-col gap-2">
        <Button
          variant="primary"
          onClick={send}
          disabled={actions.length === 0 || tooMany || decide.isPending}
        >
          Send decisions
        </Button>
        {tooMany ? (
          <p className="text-dense text-danger-text">
            Too many choices: send at most {MAX_ACTIONS}.
          </p>
        ) : null}
        {decide.error ? (
          <p role="alert" className="text-dense text-danger-text">
            {errorMessage(decide.error)}
          </p>
        ) : null}
      </div>
    </div>
  );
}
