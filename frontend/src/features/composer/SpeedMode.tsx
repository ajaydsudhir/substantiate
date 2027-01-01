import type { AskMode } from "../../api/types";

/**
 * Normal or fast. Fast answers within five minutes: no search starts after that, and the answer
 * uses the evidence found so far. Fast takes no review pause.
 */
export function SpeedMode({
  value,
  onChange,
}: {
  value: AskMode;
  onChange: (mode: AskMode) => void;
}) {
  return (
    <fieldset className="flex flex-col gap-1">
      <legend className="text-ui text-fg">Speed</legend>
      <label className="flex items-center gap-2 text-ui">
        <input
          type="radio"
          name="speed-mode"
          className="size-4 accent-accent"
          checked={value === "normal"}
          onChange={() => onChange("normal")}
        />
        Normal
      </label>
      <label className="flex items-center gap-2 text-ui">
        <input
          type="radio"
          name="speed-mode"
          className="size-4 accent-accent"
          checked={value === "fast"}
          onChange={() => onChange("fast")}
        />
        Fast (claims and evidence within 5 minutes)
      </label>
      <p className="pl-6 text-dense text-fg-muted">
        Fast: after five minutes no new search starts and the answer uses the evidence found
        so far, which may be thinner. Fast takes no review pause.
      </p>
    </fieldset>
  );
}
