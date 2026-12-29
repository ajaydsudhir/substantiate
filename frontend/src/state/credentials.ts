import { create } from "zustand";
import { createJSONStorage, persist } from "zustand/middleware";
import type { ProviderKeysIn } from "../api/types";

interface CredentialsState {
  accessKey: string | null;
  providerKeys: ProviderKeysIn;
  setAccessKey: (key: string | null) => void;
  setProviderKeys: (keys: ProviderKeysIn) => void;
  clear: () => void;
}

/**
 * Keys live in sessionStorage only: they end with the tab, and they never reach the URL,
 * localStorage, logs or error reports (frontend plan 6.2).
 */
export const useCredentials = create<CredentialsState>()(
  persist(
    (set) => ({
      accessKey: null,
      providerKeys: {},
      setAccessKey: (key) => set({ accessKey: key }),
      setProviderKeys: (keys) => set({ providerKeys: keys }),
      clear: () => set({ accessKey: null, providerKeys: {} }),
    }),
    {
      name: "substantiate.credentials",
      storage: createJSONStorage(() => sessionStorage),
      partialize: (state) => ({
        accessKey: state.accessKey,
        providerKeys: state.providerKeys,
      }),
    },
  ),
);
