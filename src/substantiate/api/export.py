"""Investigation record export: the answer, claims, verdicts, trace and cited sources.

JSON is the full record. Markdown is the same content for reading, with citations
numbered in order of first use.
"""

from decimal import Decimal
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Query, Request
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel

from substantiate.api.investigations import Found
from substantiate.api.read_port import ReadPort, Reads
from substantiate.api.schemas import (
    ClaimOut,
    EvidenceOut,
    InvestigationOut,
    TraceEventOut,
)
from substantiate.domain.investigation import InvestigationRecord
from substantiate.storage.views import EvidenceView

router = APIRouter(tags=["export"])
EXCERPT_CHARS = 240


class SkippedSourceOut(BaseModel):
    """A source the run did not search because its credential is not set (ADR 0029)."""

    source: str
    reason: str
    variable: str


class ExportOut(BaseModel):
    investigation: InvestigationOut
    claims: list[ClaimOut]
    trace: list[TraceEventOut]
    evidence: list[EvidenceOut]
    skipped_sources: list[SkippedSourceOut]


def skipped_sources(trace: list[TraceEventOut]) -> list[SkippedSourceOut]:
    """The trace events that say a source was not searched, with the reason."""
    return [
        SkippedSourceOut(
            source=str(event.decision.get("source", "")),
            reason=str(event.decision.get("reason", "")),
            variable=str(event.decision.get("variable", "")),
        )
        for event in trace
        if event.decision.get("outcome") == "not searched"
    ]


def build_export(
    port: ReadPort, record: InvestigationRecord, cost_cap_usd: Decimal | None
) -> tuple[ExportOut, list[EvidenceView]]:
    claims = port.claims(record.investigation.id)
    views: dict[UUID, EvidenceView] = {}
    for _, verdicts in claims:
        for verdict in verdicts:
            if verdict.evidence_id not in views:
                view = port.evidence(verdict.evidence_id)
                if view is not None:
                    views[verdict.evidence_id] = view
    ordered = list(views.values())
    trace = [TraceEventOut.of(e) for e in port.trace(record.investigation.id)]
    export = ExportOut(
        investigation=InvestigationOut.of(record, cost_cap_usd=cost_cap_usd),
        claims=[ClaimOut.of(claim, verdicts) for claim, verdicts in claims],
        trace=trace,
        evidence=[EvidenceOut.of(view, has_image=False) for view in ordered],
        skipped_sources=skipped_sources(trace),
    )
    return export, ordered


def render_markdown(export: ExportOut, views: list[EvidenceView]) -> str:
    number = {view.evidence.id: index for index, view in enumerate(views, start=1)}
    inv = export.investigation
    lines = [
        f"# {inv.query}",
        "",
        f"Status: {inv.status} ({inv.answer_status or 'no answer yet'}). "
        f"Spent: {inv.spent_usd or 0} USD.",
        "",
        "## Answer",
        "",
        inv.answer or "_No answer yet._",
        "",
    ]
    if inv.gaps:
        lines += ["## Gaps", ""] + [f"- {gap}" for gap in inv.gaps] + [""]
    lines += ["## Claims", ""]
    for claim in export.claims:
        lines.append(f"- **{claim.text}** ({claim.verification_status})")
        for verdict in claim.relationships:
            cite = number.get(verdict.evidence_id)
            ref = f"[{cite}]" if cite else str(verdict.evidence_id)
            lines.append(
                f"  - {verdict.relationship_type} {ref}: {verdict.explanation}"
            )
    lines += ["", "## Sources", ""]
    for view in views:
        source = view.source
        where = (
            f"page {view.evidence.location.page}" if view.evidence.location.page else ""
        )
        date = source.published_on.isoformat() if source.published_on else "undated"
        tier = source.credibility_tier or "unrated"
        excerpt = view.evidence.content[:EXCERPT_CHARS]
        lines.append(
            f"[{number[view.evidence.id]}] {source.origin}, {date}, tier {tier}"
            f"{', ' + where if where else ''}"
        )
        lines.append(f"    > {excerpt}")
    if export.skipped_sources:
        lines += ["", "## Skipped sources", ""]
        for skipped in export.skipped_sources:
            lines.append(
                f"- {skipped.source}: not searched ({skipped.reason}; "
                f"set {skipped.variable})"
            )
    return "\n".join(lines) + "\n"


@router.get("/investigations/{investigation_id}/export", response_model=None)
def export(
    record: Found,
    reads: Reads,
    request: Request,
    format: Literal["json", "markdown"] = Query(default="json"),  # noqa: A002
) -> ExportOut | PlainTextResponse:
    cap: Decimal | None = request.app.state.cost_cap_usd
    body, views = build_export(reads, record, cap)
    if format == "markdown":
        return PlainTextResponse(
            render_markdown(body, views), media_type="text/markdown"
        )
    return body
