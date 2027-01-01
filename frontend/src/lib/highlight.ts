/** Words too common to mark in a passage. */
const STOP = new Set([
  "the",
  "and",
  "for",
  "are",
  "what",
  "how",
  "does",
  "with",
  "that",
  "this",
  "from",
  "when",
  "who",
  "which",
  "many",
  "much",
  "within",
  "must",
  "can",
  "their",
  "was",
  "were",
  "has",
  "have",
  "had",
  "its",
  "not",
  "but",
  "any",
  "all",
]);

export interface Segment {
  text: string;
  /** True when the segment is a query word and should be marked. */
  hit: boolean;
}

/** The distinct query words worth marking: longer than two characters, not stop words. */
export function queryTerms(query: string): string[] {
  const words = query.toLowerCase().match(/[a-z0-9][a-z0-9.]*/g) ?? [];
  return [...new Set(words.filter((w) => w.length > 2 && !STOP.has(w)))];
}

/**
 * Split text into plain and marked segments, so the UI can mark the query words in a
 * passage without building HTML. Matching is case-insensitive.
 */
export function highlightSegments(
  text: string,
  query: string | null | undefined,
): Segment[] {
  const terms = query ? queryTerms(query) : [];
  if (terms.length === 0) return [{ text, hit: false }];
  const escaped = terms
    .sort((a, b) => b.length - a.length)
    .map((t) => t.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"));
  const pattern = new RegExp(`(${escaped.join("|")})`, "gi");
  // split with a capture group alternates plain, match, plain, ...: keep that parity
  // until after the map, and drop the empty plain pieces only at the end.
  return text
    .split(pattern)
    .map((part, index) => ({ text: part, hit: index % 2 === 1 }))
    .filter((segment) => segment.text !== "");
}
