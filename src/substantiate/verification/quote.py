"""Quote check: a quote is accepted only if it appears in the text its span covers.

Pure rule, no model. The quote and the covered text are compared after whitespace
normalisation, the same rule as the content hash, and nothing else. Case, digits and
punctuation must match exactly, so an altered number is caught.

Only character and line spans can be read from the source text. Other kinds (cells,
pointers, paths, page boxes, time ranges) are refused here rather than trusted: their
text lives in the parsed element, and a quote for them needs that element's check.
"""

from dataclasses import dataclass

from substantiate.domain.evidence import normalise_text
from substantiate.domain.spans import CharSpan, LineSpan, Span


@dataclass(frozen=True)
class QuoteCheck:
    accepted: bool
    reason: str


def text_under_span(span: CharSpan | LineSpan, source_text: str) -> str | None:
    """The source text a span covers, or None when the span runs past the source."""
    if isinstance(span, CharSpan):
        if span.end > len(source_text):
            return None
        return source_text[span.start : span.end]
    lines = source_text.splitlines()
    if span.end > len(lines):
        return None
    return "\n".join(lines[span.start - 1 : span.end])


def check_quote(quote: str, span: Span, source_text: str) -> QuoteCheck:
    wanted = normalise_text(quote)
    if not wanted:
        return QuoteCheck(accepted=False, reason="empty quote")
    if not isinstance(span, CharSpan | LineSpan):
        return QuoteCheck(
            accepted=False, reason=f"{span.kind} spans cannot be checked here"
        )
    covered = text_under_span(span, source_text)
    if covered is None:
        return QuoteCheck(accepted=False, reason="span runs past the source text")
    if wanted in normalise_text(covered):
        return QuoteCheck(accepted=True, reason="quote found in its span")
    return QuoteCheck(accepted=False, reason="quote not found in its span")
