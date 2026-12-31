import { Grid, parseGrid } from "./grid";

/**
 * A table passage as a grid. Text that does not parse as a grid is shown as written.
 * Cell ranges are not drawn yet: the API serves no span until 10.7.
 */
export function TableViewer({ content }: { content: string }) {
  const rows = parseGrid(content);
  if (rows === null) {
    return (
      <p className="text-ui whitespace-pre-wrap text-fg" aria-label="Table text">
        {content}
      </p>
    );
  }
  return <Grid rows={rows} />;
}
