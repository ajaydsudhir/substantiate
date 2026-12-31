/**
 * Rebuilds a grid from table text: one line per row, cells joined by " | " (the rendering
 * the parser stores). Null when the text is not a grid: no separator, or rows of different
 * widths. The caller then shows the text as written, never a guessed table.
 */
export function parseGrid(content: string): string[][] | null {
  const lines = content
    .split("\n")
    .map((line) => line.trim())
    .filter((line) => line.length > 0);
  if (lines.length === 0) return null;
  const rows = lines.map((line) => line.split(" | ").map((cell) => cell.trim()));
  const width = rows[0]?.length ?? 0;
  if (width < 2 || rows.some((row) => row.length !== width)) return null;
  return rows;
}

/** A grid of cells. The first row is the header. */
export function Grid({ rows }: { rows: string[][] }) {
  const [header, ...body] = rows;
  return (
    <div className="overflow-x-auto">
      <table className="w-full border-collapse text-dense text-fg">
        <thead>
          <tr>
            {(header ?? []).map((cell, col) => (
              <th
                key={col}
                scope="col"
                className="border border-border px-2 py-1 text-left font-medium"
              >
                {cell}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {body.map((row, r) => (
            <tr key={r}>
              {row.map((cell, col) => (
                <td key={col} className="border border-border px-2 py-1 align-top">
                  {cell}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
