import type { CitedEvidence, SourceOut } from "../api/types";

/** Plain-text citation for the Copy citation action. */
export function citationText(source: {
  display: string;
  origin: string;
  publishedOn: string | null;
}): string {
  const date = source.publishedOn ? ` (${source.publishedOn.slice(0, 10)})` : "";
  return `${source.display}${date}. ${source.origin}`;
}

export function citedSourceText(evidence: CitedEvidence): string {
  return citationText({
    display: evidence.display,
    origin: evidence.origin,
    publishedOn: evidence.published_on,
  });
}

export function storedSourceText(source: SourceOut): string {
  return citationText({
    display: source.publisher ?? source.origin,
    origin: source.origin,
    publishedOn: source.published_on,
  });
}
