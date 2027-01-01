import { create } from "zustand";
import { createJSONStorage, persist } from "zustand/middleware";
import { DEFAULT_OPTIONS, type AskOptions } from "../lib/ask-body";

interface PreferencesState {
  /** Starting options for each new question. Each question can still change them. */
  defaults: AskOptions;
  setDefaults: (defaults: AskOptions) => void;
}

/**
 * Saved defaults from an older build lack newer options (such as `mode`), and may hold options
 * that no longer exist. Missing options take their default; unknown ones are dropped.
 */
export function mergeDefaults(saved: unknown): AskOptions {
  const fields = (saved as { defaults?: Partial<AskOptions> } | undefined)?.defaults;
  return { ...DEFAULT_OPTIONS, ...pickKnown(fields) };
}

function pickKnown(fields: Partial<AskOptions> | undefined): Partial<AskOptions> {
  if (!fields) return {};
  const known: Partial<AskOptions> = {};
  for (const key of Object.keys(DEFAULT_OPTIONS) as (keyof AskOptions)[]) {
    if (fields[key] !== undefined) Object.assign(known, { [key]: fields[key] });
  }
  return known;
}

/** Non-secret preferences only. Keys never go here (they live in sessionStorage). */
export const usePreferences = create<PreferencesState>()(
  persist(
    (set) => ({
      defaults: DEFAULT_OPTIONS,
      setDefaults: (defaults) => set({ defaults }),
    }),
    {
      name: "substantiate.preferences",
      storage: createJSONStorage(() => localStorage),
      merge: (saved, current) => ({ ...current, defaults: mergeDefaults(saved) }),
    },
  ),
);
