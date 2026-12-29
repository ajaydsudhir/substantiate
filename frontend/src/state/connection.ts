import { create } from "zustand";

/** Connection of the live run (frontend plan 7.6). Health adds `offline` on top of these. */
export type StreamState = "connecting" | "live" | "reconnecting" | "stale" | "offline";

interface ConnectionState {
  state: StreamState;
  set: (state: StreamState) => void;
}

export const useConnection = create<ConnectionState>()((set) => ({
  state: "live",
  set: (state) => set({ state }),
}));
