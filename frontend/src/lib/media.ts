import { useSyncExternalStore } from "react";

/** Tracks a CSS media query. Breakpoints follow frontend plan 7.1. */
export function useMediaQuery(query: string): boolean {
  return useSyncExternalStore(
    (onChange) => {
      const media = window.matchMedia(query);
      media.addEventListener("change", onChange);
      return () => media.removeEventListener("change", onChange);
    },
    () => window.matchMedia(query).matches,
    () => false,
  );
}

/** 1280 px and wider: sidebar and right panel sit beside the conversation. */
export const DESKTOP_QUERY = "(min-width: 1280px)";
/** 768 px and wider: the sidebar and panel are drawers below 1280 px. */
export const TABLET_QUERY = "(min-width: 768px)";
