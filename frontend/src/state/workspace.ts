import { create } from "zustand";
import { createJSONStorage, persist } from "zustand/middleware";

export interface SessionEntry {
  id: string;
  title: string;
  createdAt: string;
  investigationIds: string[];
}

interface WorkspaceState {
  sessions: SessionEntry[];
  addSession: (id: string, title: string) => void;
  addInvestigation: (sessionId: string, investigationId: string) => void;
}

/** This tab's sessions. sessionStorage ends them with the tab (frontend plan 5.3). */
export const useWorkspace = create<WorkspaceState>()(
  persist(
    (set) => ({
      sessions: [],
      addSession: (id, title) =>
        set((state) => ({
          sessions: [
            { id, title, createdAt: new Date().toISOString(), investigationIds: [] },
            ...state.sessions,
          ],
        })),
      addInvestigation: (sessionId, investigationId) =>
        set((state) => ({
          sessions: state.sessions.map((session) =>
            session.id === sessionId && !session.investigationIds.includes(investigationId)
              ? {
                  ...session,
                  investigationIds: [...session.investigationIds, investigationId],
                }
              : session,
          ),
        })),
    }),
    {
      name: "substantiate.workspace",
      storage: createJSONStorage(() => sessionStorage),
    },
  ),
);
