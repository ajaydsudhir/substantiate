import { useLayoutEffect, useRef, useState, type KeyboardEvent } from "react";
import { Mic, Paperclip } from "lucide-react";
import { useAsk, useCreateSession } from "../../api/queries";
import { errorMessage } from "../../api/errors";
import { Button } from "../../components/ui/Button";
import { Chip } from "../../components/ui/Chip";
import { UnavailableControl } from "../../components/ui/UnavailableControl";
import { Textarea } from "../../components/ui/Input";
import {
  COMPOSER_PLACEHOLDER,
  KEYS_NOTE,
  LOW_COST_BANNER,
  UNAVAILABLE_REASON,
} from "../../copy/strings";
import { buildAskBody, type AskOptions } from "../../lib/ask-body";
import { formatUsd } from "../../lib/money";
import { setQueryParams } from "../../lib/query-params";
import { useCredentials } from "../../state/credentials";
import { usePreferences } from "../../state/preferences";
import { useWorkspace } from "../../state/workspace";
import { OptionsPopover } from "./OptionsPopover";

const QUERY_MAX_CHARS = 500;
const LINE_PX = 20;
const MAX_LINES = 6;

export interface ComposerProps {
  sessionId: string | null;
  /** True while the latest run is active, or the connection is down. Send is disabled. */
  disabledReason: string | null;
  /** Cap of the latest run. Null when no run has recorded one. */
  costCapUsd: string | null;
}

interface Chip {
  key: string;
  label: string;
}

/** One chip per option that differs from its default. Each chip removes its option. */
function activeChips(options: AskOptions): Chip[] {
  const chips: Chip[] = [];
  if (options.review) chips.push({ key: "review", label: "Review conflicts" });
  if (options.reviewBeforeAnswer)
    chips.push({ key: "review-before", label: "Review before answer" });
  if (options.lowCost) chips.push({ key: "low-cost", label: "Low-cost" });
  if (options.mode === "fast") chips.push({ key: "fast", label: "Fast · 5 min" });
  if (options.source === "github") chips.push({ key: "github", label: "Source: GitHub" });
  return chips;
}

export function Composer({ sessionId, disabledReason, costCapUsd }: ComposerProps) {
  const [text, setText] = useState("");
  const [options, setOptions] = useState<AskOptions>(
    () => usePreferences.getState().defaults,
  );
  const [error, setError] = useState<string | null>(null);
  const areaRef = useRef<HTMLTextAreaElement>(null);
  const createSession = useCreateSession();
  const ask = useAsk();
  const keys = useCredentials((state) => state.providerKeys);
  const addSession = useWorkspace((state) => state.addSession);
  const addInvestigation = useWorkspace((state) => state.addInvestigation);

  const submitting = createSession.isPending || ask.isPending;
  const counterVisible = text.length >= QUERY_MAX_CHARS * 0.9;
  const canSend = text.trim().length > 0 && !submitting && disabledReason === null;

  // Grows with the text up to six lines, then scrolls (frontend plan 7.4).
  useLayoutEffect(() => {
    const area = areaRef.current;
    if (!area) return;
    area.style.height = "auto";
    const max = LINE_PX * MAX_LINES;
    area.style.height = `${Math.min(area.scrollHeight, max)}px`;
    area.style.overflowY = area.scrollHeight > max ? "auto" : "hidden";
  }, [text]);

  async function send() {
    const query = text.trim();
    if (!canSend || query === "") return;
    setError(null);
    try {
      let session = sessionId;
      if (!session) {
        const created = await createSession.mutateAsync();
        session = created.id;
        addSession(created.id, query.slice(0, 60));
      }
      const body = buildAskBody(query, options, keys);
      const started = await ask.mutateAsync({ sessionId: session, body });
      addInvestigation(session, started.investigation_id);
      setQueryParams({ s: session, i: started.investigation_id, c: null, panel: null });
      setText("");
    } catch (failure) {
      setError(errorMessage(failure));
    }
  }

  function onKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
      event.preventDefault();
      void send();
    }
  }

  function removeChip(key: string) {
    setOptions((current) => {
      switch (key) {
        case "review":
          return { ...current, review: false };
        case "review-before":
          return { ...current, reviewBeforeAnswer: false };
        case "low-cost":
          return { ...current, lowCost: false };
        case "fast":
          return { ...current, mode: "normal" };
        default:
          return { ...current, source: "all" };
      }
    });
  }

  const chips = activeChips(options);
  const hint = disabledReason ?? (submitting ? "Sending the question" : null);

  return (
    <form
      aria-label="Ask a question"
      className="flex flex-col gap-2 rounded-composer border border-border-strong bg-surface p-3"
      onSubmit={(event) => {
        event.preventDefault();
        void send();
      }}
    >
      <label className="sr-only" htmlFor="composer">
        Question
      </label>
      <Textarea
        id="composer"
        ref={areaRef}
        rows={1}
        value={text}
        maxLength={QUERY_MAX_CHARS}
        placeholder={COMPOSER_PLACEHOLDER}
        onChange={(event) => setText(event.target.value)}
        onKeyDown={onKeyDown}
        className="resize-none border-0 bg-transparent px-1 py-1 focus-visible:outline-none"
        aria-describedby="composer-hint"
      />
      {chips.length > 0 ? (
        <div className="flex flex-wrap gap-2">
          {chips.map((chip) => (
            <Chip key={chip.key} onRemove={() => removeChip(chip.key)}>
              {chip.label}
            </Chip>
          ))}
        </div>
      ) : null}
      {options.lowCost ? (
        <p role="note" className="text-dense text-warning-text">
          {LOW_COST_BANNER}
        </p>
      ) : null}
      <div className="flex flex-wrap items-center gap-2">
        <OptionsPopover options={options} onChange={setOptions} />
        <UnavailableControl
          icon={<Paperclip className="size-4" aria-hidden="true" />}
          label="Attach"
          reason={UNAVAILABLE_REASON.attachment}
        />
        <UnavailableControl
          icon={<Mic className="size-4" aria-hidden="true" />}
          label="Voice"
          reason={UNAVAILABLE_REASON.voice}
        />
        <span className="text-dense text-fg-muted">
          {formatUsd(costCapUsd) ? `Up to ${formatUsd(costCapUsd)}` : "No cap recorded"}
        </span>
        {counterVisible ? (
          <span className="text-meta text-fg-muted" aria-live="off">
            {text.length}/{QUERY_MAX_CHARS}
          </span>
        ) : null}
        <div className="ml-auto">
          <Button variant="primary" type="submit" disabled={!canSend}>
            Send
          </Button>
        </div>
      </div>
      <p id="composer-hint" className="text-meta text-fg-subtle" role="status">
        {hint ?? (Object.keys(keys).length > 0 ? KEYS_NOTE : "")}
      </p>
      {error ? (
        <p role="alert" className="text-dense text-danger-text">
          {error}
        </p>
      ) : null}
    </form>
  );
}
