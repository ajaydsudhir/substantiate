export interface TreeRow {
  path: string;
  value: string;
}

/**
 * Structured records as stored: one "path = value" line per value. Null when any line has no
 * separator; the caller then shows the text as written.
 */
export function parseTree(content: string): TreeRow[] | null {
  const lines = content
    .split("\n")
    .map((line) => line.trim())
    .filter((line) => line.length > 0);
  if (lines.length === 0) return null;
  const rows: TreeRow[] = [];
  for (const line of lines) {
    const at = line.indexOf(" = ");
    if (at <= 0) return null;
    rows.push({ path: line.slice(0, at), value: line.slice(at + 3) });
  }
  return rows;
}

/** A structured record: each value with the path it sits at. */
export function TreeView({ content }: { content: string }) {
  const rows = parseTree(content);
  if (rows === null) {
    return (
      <p className="text-ui whitespace-pre-wrap text-fg" aria-label="Record text">
        {content}
      </p>
    );
  }
  return (
    <ul aria-label="Structured record" className="flex flex-col gap-1 text-dense">
      {rows.map((row, index) => (
        <li key={index} className="flex flex-wrap gap-2">
          <code className="font-mono text-fg-muted">{row.path}</code>
          <span className="text-fg">{row.value}</span>
        </li>
      ))}
    </ul>
  );
}
