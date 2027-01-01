import { safeHref } from "../../../lib/safe-link";
import { HighlightedText } from "../HighlightedText";

export interface LegalQuote {
  caseName: string;
  citation: string;
  court: string;
  filed: string;
  excerpt?: string;
}

const OPINION =
  /^US court opinion: (.+?), (.+?) \((.+?), filed (\d{4}-\d{2}-\d{2})\)\. (?:Excerpt: (.+?)\. )?Source: CourtListener \(Free Law Project\), \S+\.$/s;

/** A court opinion record as the CourtListener connector writes it. Null for other text. */
export function parseLegalQuote(content: string): LegalQuote | null {
  const match = OPINION.exec(content);
  if (!match) return null;
  const [, caseName = "", citation = "", court = "", filed = "", excerpt] = match;
  return {
    caseName,
    citation,
    court,
    filed,
    ...(excerpt ? { excerpt } : {}),
  };
}

/** A court opinion: court, date, case and the excerpt, with a link to the opinion. */
export function QuoteView({
  quote,
  origin,
  query = null,
}: {
  quote: LegalQuote;
  origin: string;
  query?: string | null;
}) {
  const href = safeHref(origin);
  return (
    <div className="flex flex-col gap-2">
      <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 text-dense">
        <dt className="text-fg-muted">Court</dt>
        <dd className="text-fg">{quote.court}</dd>
        <dt className="text-fg-muted">Filed</dt>
        <dd className="text-fg">{quote.filed}</dd>
        <dt className="text-fg-muted">Case</dt>
        <dd className="text-fg">{quote.caseName}</dd>
        <dt className="text-fg-muted">Citation</dt>
        <dd className="text-fg">{quote.citation}</dd>
      </dl>
      {quote.excerpt ? (
        <blockquote className="border-l-2 border-border-strong pl-3 text-ui text-fg">
          <HighlightedText text={quote.excerpt} query={query} />
        </blockquote>
      ) : null}
      {href ? (
        <a
          href={href}
          target="_blank"
          rel="noopener noreferrer"
          className="text-dense text-accent underline"
        >
          Court opinion
        </a>
      ) : null}
    </div>
  );
}
