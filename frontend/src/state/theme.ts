import { create } from "zustand";
import { createJSONStorage, persist } from "zustand/middleware";

export type ThemeMode = "system" | "light" | "dark";

interface ThemeState {
  mode: ThemeMode;
  setMode: (mode: ThemeMode) => void;
}

/** The colour theme choice. Non-secret, so it persists in localStorage. */
export const useTheme = create<ThemeState>()(
  persist(
    (set) => ({
      mode: "system",
      setMode: (mode) => set({ mode }),
    }),
    {
      name: "substantiate.theme",
      storage: createJSONStorage(() => localStorage),
    },
  ),
);

/** Whether the dark tokens apply for a mode. "system" follows the operating system. */
export function isDark(mode: ThemeMode, systemPrefersDark: boolean): boolean {
  return mode === "dark" || (mode === "system" && systemPrefersDark);
}
