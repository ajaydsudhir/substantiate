/**
 * Source code as stored, in a monospace block. The symbol or cell name is shown above it.
 * Line numbers are not drawn: the API serves no line range yet (10.7), and numbers relative
 * to the passage would look like file lines.
 */
export function CodeViewer({
  content,
  section,
}: {
  content: string;
  section: string | null;
}) {
  return (
    <figure className="flex flex-col gap-1">
      {section ? (
        <figcaption className="text-dense text-fg-muted">{section}</figcaption>
      ) : null}
      <pre className="overflow-x-auto rounded-control border border-border bg-raised p-3 font-mono text-dense text-fg whitespace-pre">
        {content}
      </pre>
    </figure>
  );
}
