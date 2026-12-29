import { QueryClientProvider } from "@tanstack/react-query";
import { AccessGate } from "../features/access/AccessGate";
import { useCredentials } from "../state/credentials";
import { queryClient } from "./queryClient";
import { ErrorBoundary } from "./ErrorBoundary";
import { Workspace } from "./Workspace";

/** The access gate until a key is set. Then the workspace. */
export function App() {
  const accessKey = useCredentials((state) => state.accessKey);
  return (
    <ErrorBoundary>
      <QueryClientProvider client={queryClient}>
        {accessKey ? <Workspace /> : <AccessGate />}
      </QueryClientProvider>
    </ErrorBoundary>
  );
}
