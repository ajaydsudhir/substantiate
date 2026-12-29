/**
 * An origin becomes a link only when it is an http or https URL. Anything else, such as
 * `javascript:` or a local identifier, stays plain text (frontend plan 6.7).
 */
export function safeHref(origin: string): string | null {
  try {
    const url = new URL(origin);
    return url.protocol === "https:" || url.protocol === "http:" ? url.href : null;
  } catch {
    return null;
  }
}
