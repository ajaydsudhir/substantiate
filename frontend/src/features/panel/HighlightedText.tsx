import { highlightSegments } from "../../lib/highlight";

/** Passage text with the query's words marked, so the reader sees what matched. */
export function HighlightedText({
  text,
  query,
}: {
  text: string;
  query: string | null | undefined;
}) {
  return (
    <>
      {highlightSegments(text, query).map((segment, index) =>
        segment.hit ? (
          <mark key={index} className="rounded-sm bg-accent/20 text-fg">
            {segment.text}
          </mark>
        ) : (
          <span key={index}>{segment.text}</span>
        ),
      )}
    </>
  );
}
