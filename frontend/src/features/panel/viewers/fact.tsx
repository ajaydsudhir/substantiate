import { safeHref } from "../../../lib/safe-link";

export interface Fact {
  concept: string;
  value: string;
  unit: string;
  period: string;
}

/**
 * A filing fact as stored: "concept = value unit; period". Null for any other text, which the
 * caller shows as written.
 */
export function parseFact(content: string): Fact | null {
  const match = /^(.+?) = (\S+)(?: (\S+))?; (.+)$/.exec(content.trim());
  if (!match) return null;
  const [, concept = "", value = "", unit = "", period = ""] = match;
  return { concept, value, unit, period };
}

/** A financial fact with its period and a link to the filing it came from. */
export function FactView({ content, origin }: { content: string; origin: string }) {
  const fact = parseFact(content);
  if (fact === null) {
    return (
      <p className="text-ui whitespace-pre-wrap text-fg" aria-label="Fact text">
        {content}
      </p>
    );
  }
  const href = safeHref(origin);
  return (
    <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 text-dense">
      <dt className="text-fg-muted">Concept</dt>
      <dd className="font-mono text-fg">{fact.concept}</dd>
      <dt className="text-fg-muted">Value</dt>
      <dd className="text-fg">{[fact.value, fact.unit].filter(Boolean).join(" ")}</dd>
      <dt className="text-fg-muted">Period</dt>
      <dd className="text-fg">{fact.period}</dd>
      {href ? (
        <>
          <dt className="text-fg-muted">Filing</dt>
          <dd>
            <a
              href={href}
              target="_blank"
              rel="noopener noreferrer"
              className="text-accent underline"
            >
              Original filing
            </a>
          </dd>
        </>
      ) : null}
    </dl>
  );
}
