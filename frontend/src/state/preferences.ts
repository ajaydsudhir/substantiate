import { create } from "zustand";
import { createJSONStorage, persist } from "zustand/middleware";
import { DEFAULT_OPTIONS, type AskOptions } from "../lib/ask-body";

interface PreferencesState {
  /** Starting options for each new question. Each question can still change them. */
  defaults: AskOptions;
  setDefaults: (defaults: AskOptions) => void;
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
    },
  ),
);
