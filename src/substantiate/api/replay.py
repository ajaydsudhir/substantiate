"""Read-only replay (step 266): recorded investigations served through the API routes.

No database, no model call, no search call. The store loads every recording in the
replay folder at start. A question is answered only if it matches a recorded question
(case, spacing and final punctuation ignored). Every recording belongs to one fixed
replay session, so the routes' session check works unchanged. Decisions are refused:
replay holds finished runs only.
"""

from collections.abc import Generator, Iterable
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from uuid import UUID, uuid5

from pydantic_settings import BaseSettings, SettingsConfigDict

from substantiate.api.read_port import ReadPort
from substantiate.api.recording import RecordedInvestigation, load
from substantiate.domain.claims import Claim, EvidenceRelationship
from substantiate.domain.investigation import InvestigationRecord, TraceEvent
from substantiate.domain.sessions import ResearchSession
from substantiate.orchestration.state import InvestigationState
from substantiate.storage.views import EvidenceView

REPLAY_SESSION_ID = uuid5(UUID(int=0), "substantiate:replay-session")


class ReplaySettings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Folder holding `investigations/*.json` and `pages/` (see docs/development.md).
    replay_dir: Path = Path("replay")


class NotRecorded(Exception):
    """The question is not in the replay set."""


class ReplaySessionUnknown(Exception):
    """The session is not the replay session."""


def normalise(question: str) -> str:
    return " ".join(question.split()).rstrip("?.!").casefold()


class _ReplayPort:
    def __init__(self, store: ReplayStore) -> None:
        self._store = store

    def record(self, investigation_id: UUID) -> InvestigationRecord | None:
        found = self._store.recording(investigation_id)
        return found.record if found else None

    def claims(
        self, investigation_id: UUID
    ) -> list[tuple[Claim, list[EvidenceRelationship]]]:
        found = self._store.recording(investigation_id)
        if found is None:
            return []
        return [(item.claim, item.relationships) for item in found.claims]

    def trace(self, investigation_id: UUID) -> list[TraceEvent]:
        found = self._store.recording(investigation_id)
        return list(found.trace) if found else []

    def evidence(self, evidence_id: UUID) -> EvidenceView | None:
        return self._store.evidence_view(evidence_id)

    def pending_state(self, investigation_id: UUID) -> InvestigationState | None:
        # A recording is a finished run: nothing waits for a person.
        return None


class ReplayStore:
    """Read store and ask path for the replay app. Holds recordings in memory."""

    def __init__(self, recordings: Iterable[RecordedInvestigation]) -> None:
        self._by_id: dict[UUID, RecordedInvestigation] = {}
        self._by_question: dict[str, UUID] = {}
        self._evidence: dict[UUID, EvidenceView] = {}
        for item in recordings:
            investigation = item.record.investigation
            key = normalise(investigation.query)
            if investigation.id in self._by_id:
                raise ValueError(f"duplicate investigation id {investigation.id}")
            if key in self._by_question:
                raise ValueError(f"duplicate recorded question {investigation.query!r}")
            canonical = item.model_copy(
                update={
                    "record": item.record.model_copy(
                        update={
                            "investigation": investigation.model_copy(
                                update={"session_id": REPLAY_SESSION_ID}
                            )
                        }
                    )
                }
            )
            self._by_id[investigation.id] = canonical
            self._by_question[key] = investigation.id
            for evidence in item.evidence:
                self._evidence.setdefault(
                    evidence.evidence.id, canonical.view_of(evidence)
                )

    @classmethod
    def from_folder(cls, folder: Path) -> ReplayStore:
        if not folder.is_dir():
            raise FileNotFoundError(f"replay folder not found: {folder}")
        return cls(load(path) for path in sorted(folder.glob("*.json")))

    def recording(self, investigation_id: UUID) -> RecordedInvestigation | None:
        return self._by_id.get(investigation_id)

    def evidence_view(self, evidence_id: UUID) -> EvidenceView | None:
        return self._evidence.get(evidence_id)

    @contextmanager
    def open(self) -> Generator[ReadPort]:
        yield _ReplayPort(self)

    def open_session(self, now: datetime) -> ResearchSession:
        return ResearchSession(id=REPLAY_SESSION_ID, created_at=now, last_seen_at=now)

    def ask(self, session_id: UUID, query: str) -> UUID:
        """The recorded investigation for this question. Raises ReplaySessionUnknown
        or NotRecorded; nothing is started and nothing is stored."""
        if session_id != REPLAY_SESSION_ID:
            raise ReplaySessionUnknown()
        investigation_id = self._by_question.get(normalise(query))
        if investigation_id is None:
            raise NotRecorded()
        return investigation_id
