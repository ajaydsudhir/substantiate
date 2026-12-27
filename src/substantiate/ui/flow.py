"""The question flow the UI runs: ask, follow the run, collect the answer.

`ask_stream` yields a snapshot for every change, so the UI can show progress. It
knows nothing of Gradio, which keeps it testable.
"""

import time
from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Any

from substantiate.ui.client import ApiClient, ApiError
from substantiate.ui.views import claim_rows, cost_summary, trace_rows

POLL_SECONDS = 2.0  # 30 polls per minute: half the API default limit of 60
CLAIM_HEADERS = [
    "Claim",
    "Verdict",
    "Evidence excerpt",
    "Source",
    "Date",
    "Tier",
    "Page",
]
TRACE_HEADERS = ["#", "Stage", "Cost (USD)", "Decision"]


@dataclass(frozen=True)
class Snapshot:
    status: str
    answer: str
    claims: list[list[str]] = field(default_factory=list)
    choices: list[tuple[str, str]] = field(default_factory=list)
    cost: str = ""
    trace: list[list[str]] = field(default_factory=list)
    session_id: str | None = None
    evidence: dict[str, dict[str, Any]] = field(default_factory=dict)
    chat: list[dict[str, str]] = field(default_factory=list)


def evidence_choices(evidence: dict[str, dict[str, Any]]) -> list[tuple[str, str]]:
    choices = []
    for evidence_id, item in evidence.items():
        source = item.get("source", {})
        page = item.get("location", {}).get("page")
        label = f"{source.get('origin', '')} · page {page or '-'}"
        choices.append((label, evidence_id))
    return choices


def ask_stream(
    api: ApiClient,
    question: str,
    session_id: str | None,
    chat: list[dict[str, str]],
    *,
    poll_seconds: float = POLL_SECONDS,
    low_cost: bool = False,
) -> Iterator[Snapshot]:
    text = question.strip()
    if not text:
        yield Snapshot("Type a question first.", "", session_id=session_id, chat=chat)
        return
    try:
        session = session_id or api.open_session()
        investigation_id = api.ask(session, text, low_cost=low_cost)
        record: dict[str, Any] = {}
        while True:
            record = api.investigation(investigation_id, session)
            if record["status"] != "running":
                break
            stage = record["stage"] or "starting"
            yield Snapshot(
                f"Running: last finished step is {stage} ({record['steps']} so far).",
                "",
                session_id=session,
                chat=chat,
            )
            time.sleep(poll_seconds)
        if record["status"] == "failed":
            yield Snapshot(
                f"The run failed ({record['failure']}). Ask again.",
                "",
                session_id=session,
                chat=chat,
            )
            return
        yield _answered(api, investigation_id, record, session, chat, text)
    except ApiError as error:
        yield Snapshot(
            f"Could not reach the API: {error}", "", session_id=session_id, chat=chat
        )


def _answered(
    api: ApiClient,
    investigation_id: str,
    record: dict[str, Any],
    session: str,
    chat: list[dict[str, str]],
    question: str,
) -> Snapshot:
    claims = api.claims(investigation_id, session)
    evidence = {
        verdict["evidence_id"]: api.evidence(verdict["evidence_id"])
        for claim in claims
        for verdict in claim["relationships"]
    }
    answer = str(record["answer"] or "")
    status = f"Answered ({record['answer_status']})."
    if record["gaps"]:
        status += " Gaps: " + "; ".join(record["gaps"])
    return Snapshot(
        status=status,
        answer=answer,
        claims=claim_rows(claims, evidence),
        choices=evidence_choices(evidence),
        cost=cost_summary(record["spent_usd"], record["cost_cap_usd"]),
        trace=trace_rows(api.trace(investigation_id, session)),
        session_id=session,
        evidence=evidence,
        chat=[
            *chat,
            {"role": "user", "content": question},
            {"role": "assistant", "content": answer},
        ],
    )
