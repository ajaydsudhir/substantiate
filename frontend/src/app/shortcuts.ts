import { useEffect } from "react";

export interface ShortcutHandlers {
  focusComposer: () => void;
  toggleSidebar: () => void;
  togglePanel: () => void;
  focusSearch: () => void;
}

function isTyping(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLElement)) return false;
  return (
    target.isContentEditable || ["INPUT", "TEXTAREA", "SELECT"].includes(target.tagName)
  );
}

/** Keyboard map from frontend plan 15. Shortcuts that would type into a field do nothing there. */
export function useShortcuts(handlers: ShortcutHandlers): void {
  useEffect(() => {
    function onKeyDown(event: KeyboardEvent) {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        handlers.focusSearch();
        return;
      }
      if (event.ctrlKey || event.metaKey || event.altKey || isTyping(event.target)) return;
      if (event.key === "/") {
        event.preventDefault();
        handlers.focusComposer();
      } else if (event.key === "[") {
        handlers.toggleSidebar();
      } else if (event.key === "]") {
        handlers.togglePanel();
      }
    }
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [handlers]);
}
