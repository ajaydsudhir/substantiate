import { create } from "zustand";
import { createJSONStorage, persist } from "zustand/middleware";

interface LayoutState {
  /** Desktop: the sidebar column is open (256 px) or a 56 px rail. */
  sidebarOpen: boolean;
  /** Desktop: the right panel is open or collapsed. */
  panelOpen: boolean;
  setSidebarOpen: (open: boolean) => void;
  setPanelOpen: (open: boolean) => void;
  /** Tablet and mobile: drawers are not persisted, so they start closed on each visit. */
  drawerSidebarOpen: boolean;
  drawerPanelOpen: boolean;
  setDrawerSidebarOpen: (open: boolean) => void;
  setDrawerPanelOpen: (open: boolean) => void;
}

/** Layout preferences hold no secret, so they persist across visits. */
export const useLayout = create<LayoutState>()(
  persist(
    (set) => ({
      sidebarOpen: true,
      panelOpen: true,
      setSidebarOpen: (open) => set({ sidebarOpen: open }),
      setPanelOpen: (open) => set({ panelOpen: open }),
      drawerSidebarOpen: false,
      drawerPanelOpen: false,
      setDrawerSidebarOpen: (open) => set({ drawerSidebarOpen: open }),
      setDrawerPanelOpen: (open) => set({ drawerPanelOpen: open }),
    }),
    {
      name: "substantiate.layout",
      storage: createJSONStorage(() => localStorage),
      partialize: (state) => ({
        sidebarOpen: state.sidebarOpen,
        panelOpen: state.panelOpen,
      }),
    },
  ),
);
