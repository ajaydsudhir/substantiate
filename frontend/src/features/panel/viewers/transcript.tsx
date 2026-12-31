export interface Segment {
  start: number;
  end: number;
  text: string;
}

const SEGMENT = /^\[(\d+(?:\.\d+)?)-(\d+(?:\.\d+)?)s\] ([\s\S]*)$/;

/** A transcript segment as stored: "[start-end s] words". Null for any other text. */
export function parseSegment(content: string): Segment | null {
  const match = SEGMENT.exec(content);
  if (!match) return null;
  return { start: Number(match[1]), end: Number(match[2]), text: match[3] ?? "" };
}

/** Seconds as m:ss.hh, for example 75.5 becomes "1:15.50". */
export function formatTime(seconds: number): string {
  const minutes = Math.floor(seconds / 60);
  const rest = seconds - minutes * 60;
  return `${minutes}:${rest.toFixed(2).padStart(5, "0")}`;
}

/**
 * A transcript segment with its time range. There is no player: playback needs the stored
 * media, which the API does not serve yet (the same gap as the PDF document route).
 */
export function TranscriptView({ content }: { content: string }) {
  const segment = parseSegment(content);
  if (segment === null) {
    return (
      <p className="text-ui whitespace-pre-wrap text-fg" aria-label="Transcript text">
        {content}
      </p>
    );
  }
  return (
    <div className="flex flex-col gap-2">
      <p className="text-dense text-fg-muted">
        {formatTime(segment.start)} to {formatTime(segment.end)}
      </p>
      <blockquote className="border-l-2 border-border-strong pl-3 text-ui text-fg">
        {segment.text}
      </blockquote>
      <p className="text-dense text-fg-subtle">
        Playback needs the stored media, which is not served yet.
      </p>
    </div>
  );
}
