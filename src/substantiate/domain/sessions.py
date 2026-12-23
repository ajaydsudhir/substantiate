from datetime import datetime
from typing import Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, model_validator


class ResearchSession(BaseModel):
    """A user session. Closing it purges its investigations; expiry closes it too."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    id: UUID
    created_at: datetime
    last_seen_at: datetime
    closed_at: datetime | None = None

    @model_validator(mode="after")
    def require_timezone(self) -> Self:
        stamps = [self.created_at, self.last_seen_at, self.closed_at]
        if any(stamp is not None and stamp.tzinfo is None for stamp in stamps):
            raise ValueError("session timestamps must be timezone-aware")
        return self

    @property
    def is_open(self) -> bool:
        return self.closed_at is None
