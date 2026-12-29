import { Badge } from "../components/ui/Badge";

/** Stage 2 shell. The workspace (frontend plan section 7) is built in Stage 3. */
export function App() {
  return (
    <main className="mx-auto flex min-h-dvh max-w-3xl flex-col gap-4 p-6">
      <h1 className="text-page font-medium">Substantiate</h1>
      <p className="text-answer text-fg-muted">
        The new workspace is in development. The current chat frontend is at{" "}
        <a className="text-accent underline" href="/app/legacy/">
          /app/legacy/
        </a>
        .
      </p>
      <Badge tone="neutral">Stage 2: design system</Badge>
    </main>
  );
}
