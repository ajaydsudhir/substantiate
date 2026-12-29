import { useEffect } from "react";
import { isDark, useTheme } from "../state/theme";

/** Puts the `dark` class on the root element, following the mode and the system setting. */
export function useApplyTheme(): void {
  const mode = useTheme((state) => state.mode);
  useEffect(() => {
    const media = window.matchMedia("(prefers-color-scheme: dark)");
    const apply = () => {
      document.documentElement.classList.toggle("dark", isDark(mode, media.matches));
    };
    apply();
    media.addEventListener("change", apply);
    return () => media.removeEventListener("change", apply);
  }, [mode]);
}
